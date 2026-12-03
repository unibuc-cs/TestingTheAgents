"""Record the frozen GPT-OSS changes after successful repeatability controls.

Each endpoint runs one test at a time. Variant locks permit disjoint workers; observation checkpoints
and the existing request journal retain paid attempts. Replayed cases supply explicitly marked stand-ins.
No selection method or stopping threshold is fitted here. See scripts/analysis/README.md.
"""

import argparse
import os
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from scripts.analysis.repeatability import MODEL, SERVING, configure, now, summarize
from traceeval.catalog import load_catalog
from traceeval.experiment.executor import read_jsonl, write_jsonl
from traceeval.experiment.generations import atomic_json, baseline_identity, file_digest, read_json, store_lock
from traceeval.experiment.manifest import baseline_copy, catalog_digest, selection_digest, tree_digest, write_manifest
from traceeval.experiment.refresh import ProbeRunner, _attempt, _case_key, _merge_cassette, serving_identity
from traceeval.experiment.replay_first import Replays, _replay_copy
from traceeval.experiment.sutloader import load_sut
from traceeval.mutation import MUTATIONS, materialize_variant


def prepare(root, workers):
    """Freeze source changes and replay them without any model calls, before collecting their outcomes."""
    configure("http://127.0.0.1:18102/v1")
    baseline = read_json(root / "phases/baseline/phase.json")
    if not baseline.get("completed_at"):
        raise ValueError("complete the baseline before preparing changes")
    path = root / "regression_plan.json"
    if path.exists():
        plan = read_json(path)
        if plan["parent"] != baseline_identity(root):
            raise ValueError("the frozen parent changed")
        if plan.get("replay_sha256"):
            if file_digest(root / "history/replay_first.jsonl") != plan["replay_sha256"]:
                raise ValueError("the frozen replays changed")
            print("Source changes and replays are already frozen; left unchanged.", flush=True)
            return
    else:
        changes = []
        for mutation in MUTATIONS:
            if (root / "variants" / mutation.id).exists():
                raise ValueError(f"refusing to overwrite an existing variant: {mutation.id}")
            source, cs = materialize_variant(mutation, root / "variants", baseline=baseline_copy(root))
            changes.append(dict(id=mutation.id, app=tree_digest(source), components=sorted(cs.ids())))
        plan = dict(
            created_at=now(),
            parent=baseline_identity(root),
            selection=selection_digest(),
            changes=changes,
            reps=3,
            prerequisite="successful fresh same-start and restarted-server repeatability controls",
        )
        atomic_json(path, plan)
    tests = read_json(root / "repeatability_plan.json")["tests"]
    jobs = [(str(root), mid, "llm", tests) for mid in ["baseline", *(v["id"] for v in plan["changes"])]]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        rows = [row for part in pool.map(_replay_copy, jobs) for row in part]
    if len(rows) != len(jobs) * len(tests):
        raise ValueError("incomplete source replays")
    write_jsonl(root / "history/replay_first.jsonl", rows)
    plan["replay_sha256"] = file_digest(root / "history/replay_first.jsonl")
    atomic_json(path, plan)
    print(f"Prepared {len(plan['changes'])} changes without model calls.", flush=True)


def inputs(root, evidence_path):
    if not evidence_path.exists():
        raise ValueError("complete successful repeatability controls are required")
    plan = read_json(root / "regression_plan.json")
    repeat = read_json(root / "repeatability_plan.json")
    evidence = read_json(evidence_path)
    if not evidence["repeatable"] or evidence["plan"] != repeat:
        raise ValueError("complete successful repeatability controls are required")
    if plan["parent"] != baseline_identity(root) or catalog_digest() != repeat["catalog"]:
        raise ValueError("the frozen baseline or catalog changed")
    if selection_digest() != plan["selection"]:
        raise ValueError("selection code changed after the plan was frozen")
    for phase in evidence["phases"].values():
        if phase["phase"]["plan"] != file_digest(root / "repeatability_plan.json"):
            raise ValueError("repeatability evidence belongs to another plan")
    if evidence["phases"]["restart"]["phase"]["reference"] != plan["parent"]["cassette"]:
        raise ValueError("repeatability evidence used another reference")
    replays = Replays.load(root)
    if replays is None:
        raise ValueError("prepare all frozen source replays first")
    if file_digest(root / "history/replay_first.jsonl") != plan["replay_sha256"]:
        raise ValueError("the frozen replays changed")
    for variant in plan["changes"]:
        if tree_digest(root / "variants" / variant["id"] / "sut") != variant["app"]:
            raise ValueError(f"frozen source changed: {variant['id']}")
        if set(replays.rows.get(variant["id"], {})) != set(repeat["tests"]):
            raise ValueError(f"incomplete replay: {variant['id']}")
    return plan, repeat, replays


def endpoint(root, name, start):
    if name == "fmi0":
        hardware = read_json(root / "hardware.json")
        if start != read_json(root / "phases/restart/phase.json")["server_start"]:
            raise ValueError("fmi0 must use the audited second server start")
        if hardware["starts"][-1]["id"] != start:
            raise ValueError("fmi0 hardware metadata differs from the audited server start")
        return hardware
    folder = root / "endpoint_audits" / name
    state, audit = read_json(folder / "phase.json"), read_json(folder / "result.json")
    if not state.get("completed_at") or not audit["agrees"] or state["server_start"] != start:
        raise ValueError("the added endpoint needs a complete agreeing audit under this server start")
    if state["result"] != file_digest(folder / "result.json"):
        raise ValueError("the added endpoint's audit changed")
    if state["reference"] != file_digest(root / "history/cassette.jsonl"):
        raise ValueError("the added endpoint was audited against another reference")
    if state["hardware"] != file_digest(folder / "hardware.json"):
        raise ValueError("the added endpoint's hardware metadata changed")
    return read_json(folder / "hardware.json")


def record(args):
    from openai import OpenAI

    root = args.root
    configure(args.url)
    plan, repeat, replays = inputs(root, args.evidence)
    hardware = endpoint(root, args.endpoint, args.server_start)
    if serving_identity("llm", SERVING) != repeat["serving"]:
        raise ValueError("endpoint serving metadata differs from the reference")
    variants = {v["id"]: v for v in plan["changes"]}
    if not args.only or len(set(args.only)) != len(args.only) or set(args.only) - set(variants):
        raise ValueError("name distinct changes from the frozen plan")
    cases = load_catalog()
    reference = root / "history/cassette.jsonl"
    with OpenAI(
        base_url=args.url, api_key=os.environ.get("TRACEEVAL_LLM_API_KEY", "EMPTY"), max_retries=0, timeout=600
    ) as transport:
        client = SimpleNamespace(model_id=MODEL, chat=transport.chat)
        for mid in args.only:
            if catalog_digest() != repeat["catalog"] or baseline_identity(root) != plan["parent"]:
                raise ValueError("baseline or catalog changed during collection")
            folder = root / "regressions" / mid
            with store_lock(folder):
                expected = dict(
                    plan=file_digest(root / "regression_plan.json"),
                    replay=file_digest(root / "history/replay_first.jsonl"),
                    evidence=file_digest(args.evidence),
                    endpoint=args.endpoint,
                    server_start=args.server_start,
                    hardware=hardware,
                    source=variants[mid]["app"],
                )
                state_path = folder / "phase.json"
                state = read_json(state_path) if state_path.exists() else dict(expected, started_at=now())
                if any(state[k] != value for k, value in expected.items()):
                    raise ValueError(f"cannot resume {mid} with changed inputs or server start")
                if state.get("completed_at"):
                    print(f"{mid}: already complete", flush=True)
                    continue
                events = [read_json(p) for p in (folder / "attempts").glob("*.json")]
                paths = list((folder / "observations").glob("*.json"))
                if len(events) != len(paths) or any(e["pending_request"] or e["state"] == "in_flight" for e in events):
                    raise ValueError(f"{mid} has an interrupted observation requiring explicit accounting")
                atomic_json(state_path, state)
                sut = load_sut(root / "variants" / mid / "sut")
                runner = ProbeRunner(sut, "llm", repeat["max_calls"])
                runner._client = client
                reached = [case for case in cases if case.id in replays.diverged(mid)]
                observations = []
                try:
                    for rep in range(plan["reps"]):
                        for case in reached:
                            path = folder / "observations" / f"{rep}-{_case_key(case.id)}.json"
                            if path.exists():
                                result = read_json(path)
                            else:
                                result = _attempt(
                                    folder, runner, case, reference, mid, float("inf"), fresh=True, rep=rep
                                )
                                atomic_json(path, result)
                                print(
                                    f"{mid} {len(observations) + 1}/{len(reached) * plan['reps']} "
                                    f"rep={rep} {case.id}: {result['reason'] or result['record']['classification']} "
                                    f"{result['record']['live_tokens']:,.0f} tokens; {result['comparison']}",
                                    flush=True,
                                )
                            observations.append(result)
                            if result["reason"] or result["pending_request"]:
                                raise ValueError(f"{mid}/{case.id}: invalid observation retained for inspection")
                finally:
                    sut.unload()
                summary = summarize(observations, [case.id for case in reached], plan["reps"])
                events = [read_json(p) for p in (folder / "attempts").glob("*.json")]
                if len(events) != len(observations) or sum(e["tokens"] for e in events) != summary["paid_tokens"]:
                    raise ValueError("request journal differs from committed observations")
                if tree_digest(root / "variants" / mid / "sut") != variants[mid]["app"]:
                    raise ValueError("source changed during recording")
                _merge_cassette(observations, folder / "cassette.jsonl", MODEL)
                summary["requests_with_multiple_answers"] = sum(
                    row["distinct"] > 1 for row in read_jsonl(folder / "cassette.jsonl")
                )
                records = [{**o["record"], "variant": mid, "cassette": o["comparison"]} for o in observations]
                stand_ins = [
                    {**row, "stand_in": True, "rep": 0, "backend": "llm"}
                    for row in replays.rows[mid].values()
                    if row["replayed"]
                ]
                write_jsonl(root / "history/variants" / f"{mid}.jsonl", [*records, *stand_ins])
                atomic_json(folder / "summary.json", summary)
                state.update(
                    completed_at=now(),
                    observations=len(observations),
                    stand_ins=len(stand_ins),
                    history=file_digest(root / "history/variants" / f"{mid}.jsonl"),
                    summary=file_digest(folder / "summary.json"),
                )
                atomic_json(state_path, state)
                print(f"{mid}: complete; {len(records)} fresh runs, {len(stand_ins)} replayed stand-ins", flush=True)


def answer_consistency(folders):
    """Include new request keys shared across changed sources in the repeatability check."""
    answers, observations = defaultdict(set), 0
    for folder in folders:
        for path in (folder / "observations").glob("*.json"):
            observation = read_json(path)
            observations += 1
            for key, alternatives in observation["answers"].items():
                answers[key].update(alternatives)
    return dict(
        observations=observations,
        unique_requests=len(answers),
        varying_requests=sorted(key for key, alternatives in answers.items() if len(alternatives) > 1),
    )


def finish(root, evidence_path):
    plan, _, replays = inputs(root, evidence_path)
    expected_ids = {v["id"] for v in plan["changes"]}
    if {p.stem for p in (root / "history/variants").glob("*.jsonl")} != expected_ids:
        raise ValueError("the standard history must contain exactly the frozen changes")
    summaries, endpoints = {}, set()
    for mid in sorted(expected_ids):
        folder = root / "regressions" / mid
        state = read_json(folder / "phase.json")
        if (
            state["plan"] != file_digest(root / "regression_plan.json")
            or state["replay"] != plan["replay_sha256"]
            or state["evidence"] != file_digest(evidence_path)
        ):
            raise ValueError(f"mixed recording inputs: {mid}")
        endpoint(root, state["endpoint"], state["server_start"])
        endpoints.add(state["endpoint"])
        if not state.get("completed_at") or state["history"] != file_digest(root / "history/variants" / f"{mid}.jsonl"):
            raise ValueError(f"incomplete or changed history: {mid}")
        if state["summary"] != file_digest(folder / "summary.json"):
            raise ValueError(f"changed summary: {mid}")
        rows = read_jsonl(root / "history/variants" / f"{mid}.jsonl")
        expected = {(test, rep) for test in replays.diverged(mid) for rep in range(plan["reps"])}
        expected |= {(test, 0) for test in replays.replayed(mid)}
        actual = [(row["test_id"], row["rep"]) for row in rows]
        if len(set(actual)) != len(actual) or set(actual) != expected:
            raise ValueError(f"missing or duplicate planned observation: {mid}")
        summaries[mid] = read_json(folder / "summary.json")
    consistency = answer_consistency(root / "regressions" / mid for mid in sorted(expected_ids))
    if consistency["observations"] != sum(row["observations"] for row in summaries.values()):
        raise ValueError("raw observation count differs from completed summaries")
    comparison = Counter()
    for summary in summaries.values():
        comparison.update(summary["comparison"])
    write_manifest(
        root,
        "changes",
        backend="llm",
        reps=plan["reps"],
        workers=len(endpoints),
        workers_per_endpoint=1,
        endpoints=sorted(endpoints),
        config={},
        reached_only=True,
        selection=plan["selection"],
        protocol="three fresh runs per reached pair; separately audited sequential endpoints",
    )
    atomic_json(
        root / "regressions/result.json",
        dict(
            plan=file_digest(root / "regression_plan.json"),
            changes=summaries,
            paid_tokens=sum(row["paid_tokens"] for row in summaries.values()),
            observations=sum(row["observations"] for row in summaries.values()),
            stand_ins=sum(len(replays.replayed(mid)) for mid in expected_ids),
            comparison=dict(comparison),
            answer_consistency=consistency,
            endpoints=sorted(endpoints),
            completed_at=now(),
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare", "record", "finish"])
    parser.add_argument("--root", type=Path, default=Path("runs/gptoss8_exact"))
    parser.add_argument("--evidence", type=Path, default=Path("docs/results/gptoss8_exact/evidence.json"))
    parser.add_argument("--only", nargs="+")
    parser.add_argument("--endpoint", choices=["fmi0", "hpc"])
    parser.add_argument("--server-start")
    parser.add_argument("--url")
    parser.add_argument("--workers", type=int, default=4, help="CPU processes for prepare")
    args = parser.parse_args()
    if args.command == "prepare":
        if args.workers < 1:
            parser.error("--workers must be positive")
        prepare(args.root, args.workers)
    elif args.command == "finish":
        finish(args.root, args.evidence)
    elif not all((args.only, args.endpoint, args.server_start, args.url)):
        parser.error("record requires --only, --endpoint, --server-start and --url")
    else:
        record(args)
