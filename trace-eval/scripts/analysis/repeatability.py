"""Record an unchanged application across two server starts, then compare answers and outcomes.

Each phase makes three fresh, sequential passes. Per-observation checkpoints retain all outcomes,
including invalid runs, and the request journal exposes interrupted calls. The reference cassette
only supplies comparison answers; it never answers a live request. See scripts/analysis/README.md.
"""

import argparse
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from traceeval.catalog import load_catalog
from traceeval.experiment.executor import read_jsonl, write_jsonl
from traceeval.experiment.generations import atomic_json, file_digest, read_json, store_lock
from traceeval.experiment.manifest import baseline_copy, catalog_digest, tree_digest, write_manifest
from traceeval.experiment.refresh import ProbeRunner, _attempt, _case_key, _merge_cassette, outcome, serving_identity
from traceeval.experiment.sutloader import load_sut
from traceeval.mutation import materialize_variant

MODEL = "openai/gpt-oss-120b"
PHASES = ("baseline", "same_start", "restart")
SERVING = "vllm031-gptoss120b-tp2-seed0-no-prefix-cache-sequential-ctx32768"


def now():
    return datetime.now(timezone.utc).isoformat()


def configure(url):
    if "," in url:
        raise ValueError("repeatability requires exactly one endpoint")
    os.environ.pop("TRACEEVAL_CACHE", None)
    os.environ.update(
        TRACEEVAL_LLM_BASE_URL=url,
        TRACEEVAL_LLM_MODEL=MODEL,
        TRACEEVAL_LLM_MAX_TOKENS="4096",
        TRACEEVAL_JUDGE="qwen",  # The llm-engine alias: the actual judge is GPT-OSS on this same endpoint.
    )


def validate_phase(phase, start, previous):
    """The control shares the reference's start; the restart control must use a different start."""
    if phase == "baseline":
        return
    baseline = previous["baseline"]
    if not baseline.get("completed_at"):
        raise ValueError("the baseline phase is incomplete")
    if (start == baseline["server_start"]) != (phase == "same_start"):
        raise ValueError("server-start identity does not match the requested phase")
    if phase == "restart" and not previous.get("same_start", {}).get("completed_at"):
        raise ValueError("the same-start control must finish before the restart")


def record(root, phase, start, url, serving_id=SERVING):
    from openai import OpenAI

    configure(url)
    sys.dont_write_bytecode = True
    cases = load_catalog()
    identity = serving_identity("llm", serving_id)
    if not identity["servers"] or identity["servers"][0]["version"] is None:
        raise ValueError("the model server must be reachable before recording")
    if MODEL not in {m["id"] for s in identity["servers"] for m in s["models"]}:
        raise ValueError("the endpoint does not serve the planned model")
    plan_path = root / "repeatability_plan.json"
    if not plan_path.exists():
        if phase != "baseline":
            raise ValueError("record the baseline first")
        materialize_variant(None, root / "variants")
        write_manifest(root, "baseline", backend="llm", reps=3, workers=1, config={}, answers="by what they say")
        atomic_json(
            plan_path,
            dict(
                created_at=now(),
                app=tree_digest(baseline_copy(root)),
                catalog=catalog_digest(),
                serving=identity,
                tests=[c.id for c in cases],
                reps=3,
                temperature=0,
                max_calls=128,
                max_tokens=4096,
                phases=list(PHASES),
                order="repetition, then catalog order",
                automatic_http_retries=0,
            ),
        )
    plan = read_json(plan_path)
    if identity != plan["serving"] or catalog_digest() != plan["catalog"]:
        raise ValueError("serving metadata or catalog changed")
    if tree_digest(baseline_copy(root)) != plan["app"] or [c.id for c in cases] != plan["tests"]:
        raise ValueError("source snapshot or test order changed")
    previous = {
        p: read_json(root / "phases" / p / "phase.json")
        for p in PHASES
        if (root / "phases" / p / "phase.json").exists()
    }
    validate_phase(phase, start, previous)
    reference = root / "history/cassette.jsonl" if phase != "baseline" else root / "empty-reference.jsonl"
    if phase == "baseline" and reference.exists():
        raise ValueError("the baseline comparison reference must be empty")
    expected = dict(
        plan=file_digest(plan_path),
        server_start=start,
        reference=file_digest(reference) if reference.exists() else None,
    )
    folder = root / "phases" / phase
    state_path = folder / "phase.json"
    if state_path.exists():
        state = read_json(state_path)
        if any(state[k] != v for k, v in expected.items()):
            raise ValueError("cannot resume under a different plan, server start or reference")
        if state.get("completed_at"):
            print(f"{phase}: already complete", flush=True)
            return
    else:
        state = dict(expected, started_at=now())
        atomic_json(state_path, state)
    # Never silently turn a crashed request or an uncommitted observation into a free retry.
    events = list((folder / "attempts").glob("*.json"))
    checkpoints = list((folder / "observations").glob("*.json"))
    if len(events) != len(checkpoints) or any(read_json(p)["pending_request"] for p in events):
        raise ValueError("an interrupted observation needs explicit accounting before resumption")
    sut = load_sut(baseline_copy(root))
    runner = ProbeRunner(sut, "llm", plan["max_calls"])
    transport = OpenAI(
        base_url=url, api_key=os.environ.get("TRACEEVAL_LLM_API_KEY", "EMPTY"), max_retries=0, timeout=600
    )
    runner._client = SimpleNamespace(model_id=MODEL, chat=transport.chat)
    observations = []
    try:
        for rep in range(plan["reps"]):
            for case in cases:
                path = folder / "observations" / f"{rep}-{_case_key(case.id)}.json"
                if path.exists():
                    result = read_json(path)
                else:
                    result = _attempt(folder, runner, case, reference, phase, float("inf"), fresh=True, rep=rep)
                    atomic_json(path, result)
                    rec = result["record"]
                    print(
                        f"{phase} {len(observations) + 1}/{len(cases) * plan['reps']} rep={rep} {case.id}: "
                        f"{result['reason'] or rec['classification']} {rec['live_tokens']:,.0f} tokens; "
                        f"answers {result['comparison']}",
                        flush=True,
                    )
                observations.append(result)
                if result["pending_request"] or result["reason"] in {"call_limit", "checkpoint_io"}:
                    raise ValueError("unresolved request cost or execution limit; inspect the saved observation")
    finally:
        transport.close()
        sut.unload()
    if tree_digest(baseline_copy(root)) != plan["app"] or catalog_digest() != plan["catalog"]:
        raise ValueError("source or catalog changed during recording")
    _merge_cassette(observations, folder / "cassette.jsonl", MODEL)
    records = [{**o["record"], "cassette": o["comparison"]} for o in observations]
    history_name = {"baseline": "baseline", "same_start": "unchanged", "restart": "restart_unchanged"}[phase]
    write_jsonl(root / "history" / f"{history_name}.jsonl", records)
    if phase == "baseline":
        _merge_cassette(observations, root / "history/cassette.jsonl", MODEL)
    state.update(completed_at=now(), observations=len(observations), cassette=file_digest(folder / "cassette.jsonl"))
    atomic_json(state_path, state)


def summarize(observations, test_ids, reps):
    """Require every planned observation; invalid runs do not silently become majority labels."""
    groups = defaultdict(list)
    seen = set()
    counts = Counter()
    for obs in observations:
        rec = obs["record"]
        key = (rec["test_id"], rec["rep"])
        if key in seen:
            raise ValueError("duplicate observation")
        seen.add(key)
        groups[rec["test_id"]].append(obs)
        counts.update(obs["comparison"])
    if seen != {(t, r) for t in test_ids for r in range(reps)}:
        raise ValueError("missing or unexpected planned observation")
    labels, outcomes, unstable, varying_outcomes, invalid = {}, {}, [], [], []
    for test in test_ids:
        rows = groups[test]
        if any(o["reason"] or o["pending_request"] for o in rows):
            invalid.append(test)
            continue
        passes = [o["record"]["passed"] for o in rows]
        labels[test] = sum(passes) > reps / 2
        if len(set(passes)) > 1:
            unstable.append(test)
        signatures = [outcome(o["record"]) for o in rows]
        outcomes[test] = signatures[0] if len(set(signatures)) == 1 else None
        if outcomes[test] is None:
            varying_outcomes.append(test)
    return dict(
        observations=len(observations),
        valid=sum(not o["reason"] and not o["pending_request"] for o in observations),
        labels=labels,
        outcomes=outcomes,
        unstable=unstable,
        varying_outcomes=varying_outcomes,
        invalid=invalid,
        comparison=dict(counts),
        paid_tokens=sum(o["record"]["live_tokens"] for o in observations),
    )


def audit_endpoint(root, name, start, url, tests=None):
    """Three fresh passes on an endpoint or a predefined subset, outside the restart study."""
    from openai import OpenAI

    if not name or not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError("an audit needs a simple name")
    configure(url)
    plan = read_json(root / "repeatability_plan.json")
    test_ids = plan["tests"] if tests is None else list(tests)
    if not test_ids or len(set(test_ids)) != len(test_ids) or set(test_ids) - set(plan["tests"]):
        raise ValueError("audit tests must be distinct members of the frozen catalog")
    folder = root / "endpoint_audits" / name
    hardware = read_json(folder / "hardware.json")
    if hardware["starts"][0]["id"] != start or len(set(hardware["gpus"])) != 2:
        raise ValueError("capture this endpoint's server start and GPU identities first")
    if hardware["revision"] != read_json(root / "hardware.json")["revision"]:
        raise ValueError("the added endpoint must use the same model revision")
    identity = serving_identity("llm", plan["serving"]["id"])
    if identity != plan["serving"] or catalog_digest() != plan["catalog"]:
        raise ValueError("serving metadata or catalog changed")
    if tree_digest(baseline_copy(root)) != plan["app"]:
        raise ValueError("the baseline source changed")
    reference = root / "history/cassette.jsonl"
    baseline_state = read_json(root / "phases/baseline/phase.json")
    if not baseline_state.get("completed_at") or file_digest(reference) != baseline_state["cassette"]:
        raise ValueError("the completed, fixed baseline is required")
    expected = dict(
        plan=file_digest(root / "repeatability_plan.json"),
        server_start=start,
        hardware=file_digest(folder / "hardware.json"),
        reference=file_digest(reference),
        reps=3,
    )
    if tests is not None:
        expected["tests"] = test_ids
    with store_lock(folder):
        state_path = folder / "phase.json"
        state = read_json(state_path) if state_path.exists() else dict(expected, started_at=now())
        if any(state[k] != value for k, value in expected.items()):
            raise ValueError("cannot resume an audit with changed inputs or server start")
        events = [read_json(p) for p in (folder / "attempts").glob("*.json")]
        paths = list((folder / "observations").glob("*.json"))
        if len(events) != len(paths) or any(e["pending_request"] or e["state"] == "in_flight" for e in events):
            raise ValueError("an interrupted audit observation needs explicit accounting")
        atomic_json(state_path, state)
        sut = load_sut(baseline_copy(root))
        transport = OpenAI(
            base_url=url, api_key=os.environ.get("TRACEEVAL_LLM_API_KEY", "EMPTY"), max_retries=0, timeout=600
        )
        runner = ProbeRunner(sut, "llm", plan["max_calls"])
        runner._client = SimpleNamespace(model_id=MODEL, chat=transport.chat)
        observations = []
        try:
            selected = {c.id: c for c in load_catalog()}
            jobs = [(rep, selected[t]) for rep in range(expected["reps"]) for t in test_ids]
            for index, (rep, case) in enumerate(jobs):
                path = folder / "observations" / f"{rep}-{_case_key(case.id)}.json"
                if path.exists():
                    result = read_json(path)
                else:
                    result = _attempt(
                        folder, runner, case, reference, "endpoint_audit", float("inf"), fresh=True, rep=rep
                    )
                    atomic_json(path, result)
                    print(
                        f"audit {name} {index + 1}/{len(jobs)} rep={rep} {case.id}: "
                        f"{result['reason'] or result['record']['classification']} {result['comparison']}",
                        flush=True,
                    )
                observations.append(result)
                if result["pending_request"] or result["reason"] in {"call_limit", "checkpoint_io"}:
                    raise ValueError("unresolved audit request or execution limit")
        finally:
            transport.close()
            sut.unload()
        data = summarize(observations, test_ids, expected["reps"])
        baseline = summarize(
            [read_json(p) for p in (root / "phases/baseline/observations").glob("*.json")], plan["tests"], plan["reps"]
        )
        data["outcome_differences"] = sorted(
            t for t, value in data["outcomes"].items() if value != baseline["outcomes"][t]
        )
        data["agrees"] = not (
            data["invalid"]
            or data["varying_outcomes"]
            or data["outcome_differences"]
            or data["comparison"]["differ"]
            or baseline["invalid"]
            or baseline["varying_outcomes"]
        ) and (data["comparison"]["known"] == data["comparison"]["requests"])
        if (
            tree_digest(baseline_copy(root)) != plan["app"]
            or catalog_digest() != plan["catalog"]
            or file_digest(reference) != expected["reference"]
        ):
            raise ValueError("audit inputs changed during collection")
        events = [read_json(p) for p in (folder / "attempts").glob("*.json")]
        if sum(e["tokens"] for e in events) != data["paid_tokens"]:
            raise ValueError("audit cost journal differs from observations")
        atomic_json(folder / "result.json", data)
        state.update(
            completed_at=state.get("completed_at") or now(),
            observations=len(observations),
            result=file_digest(folder / "result.json"),
        )
        atomic_json(state_path, state)


def report(root, out):
    plan = read_json(root / "repeatability_plan.json")
    if tree_digest(baseline_copy(root)) != plan["app"]:
        raise ValueError("the source snapshot changed")
    hardware = read_json(root / "hardware.json")
    if len(hardware["starts"]) != 2 or len(set(hardware["gpus"])) != 2:
        raise ValueError("retain both server starts and both distinct GPU identities")
    evidence = dict(plan=plan, hardware=hardware, phases={})
    lines = [
        "# GPT-OSS repeatability across server starts",
        "",
        "The unchanged current application is recorded in three phases: a reference, a same-start control, "
        "and a control after restarting the server. Each phase makes three sequential passes over all 180 tests. "
        "Every request is fresh; client answer caches, prefix caching and automatic HTTP retries are disabled. "
        "One GPT-OSS-120B copy spans fmi0 GPUs 0 and 1, with vLLM 0.31.0, tensor parallelism 2, seed 0, "
        "32,768-token context and a 4,096-token response limit. The agents and judge use the same model.",
        "Batch-invariant kernels are " + ("enabled" if hardware.get("batch_invariant") else "disabled") + ".",
        "",
        "Answer comparison uses application-visible text and tool names/arguments. Generated tool-call IDs "
        "are normalized in request keys and excluded from answer equality; usage and hidden reasoning are "
        "not compared. Unknown requests after conversation divergence are counted separately. Invalid runs "
        "are retained, and a test missing any planned valid observation receives no majority label.",
        "",
        "| Phase | Valid runs | Majority failing tests | Tests with varying outcomes | Requests | "
        "Known / different answers | Novel requests | Paid tokens |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    states = {}
    for phase in PHASES:
        folder = root / "phases" / phase
        state = read_json(folder / "phase.json")
        validate_phase(phase, state["server_start"], states)
        if not state.get("completed_at") or state["plan"] != file_digest(root / "repeatability_plan.json"):
            raise ValueError("incomplete phase or changed plan")
        expected_reference = None if phase == "baseline" else file_digest(root / "history/cassette.jsonl")
        if state["reference"] != expected_reference:
            raise ValueError("the fixed comparison reference changed")
        if state["server_start"] != hardware["starts"][int(phase == "restart")]["id"]:
            raise ValueError("phase identity differs from the saved server metadata")
        states[phase] = state
        observations = [read_json(p) for p in sorted((folder / "observations").glob("*.json"))]
        data = summarize(observations, plan["tests"], plan["reps"])
        events = [read_json(p) for p in (folder / "attempts").glob("*.json")]
        if len(events) != len(observations) or any(e["pending_request"] or e["state"] == "in_flight" for e in events):
            raise ValueError("unaccounted request or attempt")
        if sum(e["tokens"] for e in events) != data["paid_tokens"]:
            raise ValueError("request journal and observation cost differ")
        if file_digest(folder / "cassette.jsonl") != state["cassette"]:
            raise ValueError("phase cassette changed")
        entries = read_jsonl(folder / "cassette.jsonl")
        data["requests_with_multiple_answers"] = sum(e["distinct"] > 1 for e in entries)
        data["unique_requests"] = len(entries)
        data["phase"] = state
        evidence["phases"][phase] = data
        c = data["comparison"]
        known = "n/a" if phase == "baseline" else f"{c['known']} / {c['differ']}"
        novel = "n/a" if phase == "baseline" else str(c["requests"] - c["known"])
        lines.append(
            f"| {phase} | {data['valid']} / {data['observations']} | {sum(not x for x in data['labels'].values())} | "
            f"{len(data['varying_outcomes'])} | {c['requests']} | {known} | {novel} | {data['paid_tokens']:,.0f} |"
        )
    reference = evidence["phases"]["baseline"]
    for phase, data in evidence["phases"].items():
        flips = sorted(
            t for t, label in data["labels"].items() if t in reference["labels"] and label != reference["labels"][t]
        )
        data["majority_flips"] = flips
        data["outcome_differences"] = sorted(
            t
            for t, signature in data["outcomes"].items()
            if t in reference["outcomes"] and signature != reference["outcomes"][t]
        )
        lines += [
            "",
            f"**{phase}:** {data['requests_with_multiple_answers']} of {data['unique_requests']} distinct request keys "
            f"receive multiple answers within this phase. Majority flips against the reference: "
            f"{len(flips)} ({', '.join(flips) or 'none'}). Differences in pass/fail, classification or failed checks: "
            f"{len(data['outcome_differences'])}. Tests with invalid observations: "
            f"{', '.join(data['invalid']) or 'none'}.",
        ]
    evidence["repeatable"] = all(
        not (
            data["invalid"]
            or data["varying_outcomes"]
            or data["outcome_differences"]
            or data["requests_with_multiple_answers"]
            or data["comparison"]["differ"]
        )
        and (phase == "baseline" or data["comparison"]["known"] == data["comparison"]["requests"])
        for phase, data in evidence["phases"].items()
    )
    lines += [
        "",
        "**Assessment:** "
        + (
            "All planned observations agree on application-visible answers and test outcomes. "
            "Further change comparisons can proceed under these measured settings."
            if evidence["repeatable"]
            else "The controls do not establish repeatability. Replayed outcomes are not verified live outcomes."
        ),
    ]
    lines += [
        "",
        "Agreement is evidence for this application, request set and serving configuration, not a guarantee "
        "for future requests. Any observed answer variation violates the exact-replay assumption on those "
        "requests even when test outcomes agree. Comparisons with other recordings require matching "
        "application and serving evidence; these controls do not isolate the effect of any single serving flag. "
        "Raw observations, answer alternatives, costs and phase identities remain under "
        f"`{root.as_posix()}`.",
        "",
    ]
    out.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(out.with_name("evidence.json"), evidence)
    out.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["record", "report", "audit"])
    parser.add_argument("--root", type=Path, default=Path("runs/gptoss8_exact"))
    parser.add_argument("--phase", choices=PHASES)
    parser.add_argument("--server-start", help="process identity including its start time, captured from the host")
    parser.add_argument("--serving-id", default=SERVING, help="explicit identity when recording a new serving setup")
    parser.add_argument("--audit-name", help="added endpoint's folder under endpoint_audits; separate from the study")
    parser.add_argument(
        "--tests", nargs="+", help="predefined audit subset; use disjoint subsets for concurrent checks"
    )
    parser.add_argument("--url", default="http://127.0.0.1:18102/v1")
    parser.add_argument("--out", type=Path, default=Path("docs/results/gptoss8_exact/repeatability.md"))
    args = parser.parse_args()
    if args.command == "report":
        report(args.root, args.out)
    elif args.command == "audit":
        if not args.server_start or not args.audit_name:
            parser.error("audit requires --audit-name and --server-start")
        audit_endpoint(args.root, args.audit_name, args.server_start, args.url, args.tests)
    elif not args.phase or not args.server_start:
        parser.error("record requires --phase and --server-start")
    else:
        with store_lock(args.root):
            record(args.root, args.phase, args.server_start, args.url, args.serving_id)
