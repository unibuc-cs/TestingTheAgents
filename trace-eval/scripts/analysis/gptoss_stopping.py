"""Freeze and evaluate a GPT-OSS stopping study with separate learning, calibration and test changes.

Source selection uses seeded mutation kinds, never outcomes. A fresh qualified reference and a concurrent
audit are required before collection. Existing recorders retain paid attempts; the shared stopping rule
fits thresholds only on calibration changes. See scripts/analysis/README.md for the protocol.
"""

import argparse
import hashlib
import json
import math
import random
import re
import statistics
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from traceeval.experiment.generations import atomic_json, baseline_identity, file_digest, read_json
from traceeval.experiment.manifest import baseline_copy, catalog_digest, selection_digest, tree_digest
from traceeval.experiment.stopping import group_of, stop_values, threshold
from traceeval.mutation import materialize_variant
from traceeval.mutation.generator import generated, kind_of

SERVING = "vllm031-gptoss120b-tp2-seed0-batch-invariant-prefix-off-ctx32768"
ROLES = ("learning", "calibration", "evaluation")
COUNTS = {
    "text": (8, 24, 24),
    "steps": (8, 16, 16),
    "code": (4, 12, 12),
    "configuration": (4, 12, 12),
    "control": (0, 4, 4),
}
KINDS = {
    "text": {"agentdesc", "promptdel", "ruledel", "rewrap", "tooldesc", "paramdesc"},
    "steps": {"stepdel", "stepswap", "guarddel", "whennot"},
    "code": {"argswap", "condnot"},
    "configuration": {"setting"},
    "control": {"comment"},
}


def rank(name, seed):
    return hashlib.sha256(f"{seed}:{name}".encode()).hexdigest()


def assign(pool, counts, seed):
    """Balance the selected source pool across operators, then fill disjoint predefined role sizes."""
    groups = defaultdict(list)
    for row in sorted(pool, key=lambda r: rank(r["id"], seed)):
        groups[row["kind"]].append(row)
    chosen = []
    while len(chosen) < sum(counts):
        kinds = sorted((k for k, rows in groups.items() if rows), key=lambda k: rank(k, seed))
        if not kinds:
            raise ValueError(f"only {len(chosen)} distinct sources, need {sum(counts)}")
        for kind in kinds:
            chosen.append(groups[kind].pop(0))
            if len(chosen) == sum(counts):
                break
    random.Random(seed).shuffle(chosen)
    result, offset = [], 0
    for role, count in zip(ROLES, counts, strict=True):
        result.extend({**row, "role": role} for row in chosen[offset : offset + count])
        offset += count
    return result


def prepare(root, source_parent, seed):
    """Freeze new source identities and roles without reading any changed-run outcomes."""
    if (root / "plan.json").exists():
        raise ValueError("membership is already frozen; do not resample after seeing outcomes")
    source = baseline_copy(source_parent)
    old_plan = read_json(source_parent / "regression_plan.json")
    excluded = {v["app"] for v in old_plan["changes"]} | {tree_digest(source)}
    mutations, pools, aliases = generated(source), defaultdict(list), []
    scratch = root / "candidate_scratch"
    scratch.mkdir(parents=True, exist_ok=True)
    seen = set(excluded)
    with tempfile.TemporaryDirectory(dir=scratch, ignore_cleanup_errors=True) as directory:
        work = Path(directory).resolve()
        if not work.is_relative_to(scratch.resolve()):
            raise ValueError("candidate scratch escaped its workspace")
        for mid, mutation in sorted(mutations.items()):
            kind = kind_of(mid)
            stratum = next((name for name, kinds in KINDS.items() if kind in kinds), None)
            if stratum is None:
                continue
            if kind == "condnot" and not all(e[1].startswith(("services/", "tools/")) for e in mutation.edits):
                continue  # Transport and harness faults are outside this stopping-calibration study.
            path, change = materialize_variant(mutation, work, baseline=source)
            fingerprint = tree_digest(path)
            if fingerprint in seen:
                aliases.append(mid)
                continue
            seen.add(fingerprint)
            pools[stratum].append(dict(id=mid, source=fingerprint, stratum=stratum, kind=kind, group=group_of(change)))
    cases = []
    for index, (stratum, counts) in enumerate(COUNTS.items()):
        for row in assign(pools[stratum], counts, seed + index):
            path, change = materialize_variant(mutations[row["id"]], root / "sources", baseline=source)
            if tree_digest(path) != row["source"]:
                raise ValueError("source changed while freezing membership")
            cases.append({**row, "members": [], "components": sorted(change.ids())})
    if len({c["source"] for c in cases}) != len(cases):
        raise ValueError("source aliases crossed study roles")
    plan = {
        "protocol": "gptoss-stopping-v1",
        "source": tree_digest(source),
        "source_parent": str(source_parent.resolve()),
        "selection": selection_digest(),
        "catalog": catalog_digest(),
        "seed": seed,
        "serving_id": SERVING,
        "scope": "single edits to model-visible text, skill steps, tool/service code and configuration, "
        "with comment controls; no historical outcomes used to select or label them",
        "source_aliases_excluded": aliases,
        "excluded_previous_sources": sorted(excluded),
        "eligible_counts": {k: len(v) for k, v in pools.items()},
        "counts": COUNTS,
        "cases": cases,
        "alpha": 0.1,
        "methods": ["adaptive_bayes"],
        "policies": ["fixed_0.05", "calibrated", "no_early_stop"],
        "budgets": [0.02, 0.05, 0.1, 0.2, 0.5, 1.0, None],
        "repetitions": "two observations; a third if complete outcomes disagree",
        "confirmation": True,
        "coverage_floor": True,
        "parallel_workers": 16,
        "parallel_audit": "three full passes, catalog-order subsets assigned modulo the worker count",
        "reference": "new baseline with agreeing same-start and restarted-server controls; no old outcomes inherited",
    }
    atomic_json(root / "plan.json", plan)
    print(f"Frozen {len(cases)} sources: {dict(Counter(c['role'] for c in cases))}", flush=True)
    print(f"Eligible source counts: {plan['eligible_counts']}", flush=True)


def verify_plan(root):
    plan = read_json(root / "plan.json")
    amendment = plan.get("execution_amendment")
    if amendment:
        original_path = root / "plan.initial.json"
        original = read_json(original_path)
        allowed = {"parallel_workers", "parallel_audit", "execution_amendment"}
        if file_digest(original_path) != amendment["previous_plan"] or {
            k: v for k, v in plan.items() if k not in allowed
        } != {k: v for k, v in original.items() if k not in allowed}:
            raise ValueError("execution amendment changed source membership or experimental policies")
        membership = hashlib.sha256(json.dumps(plan["cases"], sort_keys=True).encode()).hexdigest()
        if (
            membership != amendment["source_membership"]
            or plan["parallel_workers"] != amendment["workers"]
            or original["parallel_workers"] != amendment["previous_workers"]
        ):
            raise ValueError("execution amendment identity changed")
    if plan["selection"] != selection_digest() or plan["catalog"] != catalog_digest():
        raise ValueError("selection code or catalog changed after membership was frozen")
    cases = plan["cases"]
    if len({c["id"] for c in cases}) != len(cases) or len({c["source"] for c in cases}) != len(cases):
        raise ValueError("study roles contain duplicate ids or sources")
    if {c["source"] for c in cases} & set(plan["excluded_previous_sources"]):
        raise ValueError("an earlier source was reused")
    for case in cases:
        if tree_digest(root / "sources" / case["id"] / "sut") != case["source"]:
            raise ValueError(f"frozen source changed: {case['id']}")
    for stratum, counts in plan["counts"].items():
        actual = [sum(c["stratum"] == stratum and c["role"] == role for c in cases) for role in ROLES]
        if actual != list(counts):
            raise ValueError(f"role sizes changed: {stratum}")
    return plan


def bind_reference(root, parent):
    """Bind only complete agreeing controls to the already frozen source selection."""
    plan = verify_plan(root)
    evidence = read_json(parent / "evidence.json")
    if not evidence["repeatable"] or evidence["plan"]["serving"]["id"] != plan["serving_id"]:
        raise ValueError("a qualified reference with the planned serving configuration is required")
    if not evidence["hardware"].get("batch_invariant") or evidence["plan"]["app"] != plan["source"]:
        raise ValueError("reference hardware mode or application differs")
    if evidence["phases"]["baseline"]["phase"]["plan"] != file_digest(parent / "repeatability_plan.json"):
        raise ValueError("reference evidence changed")
    binding = {
        "plan": file_digest(root / "plan.json"),
        "parent": str(parent.resolve()),
        "identity": baseline_identity(parent),
        "evidence": file_digest(parent / "evidence.json"),
        "serving": evidence["plan"]["serving"],
        "server_start": evidence["hardware"]["starts"][-1]["id"],
    }
    endpoint_path = root / "endpoints.json"
    endpoints = (
        read_json(endpoint_path)
        if endpoint_path.exists()
        else {"fmi0": {"server_start": binding["server_start"], "shards": list(range(plan["parallel_workers"]))}}
    )
    assigned = [shard for endpoint in endpoints.values() for shard in endpoint["shards"]]
    if (
        set(endpoints) - {"fmi0", "hpc"}
        or endpoints.get("fmi0", {}).get("server_start") != binding["server_start"]
        or any(not endpoint["shards"] or not endpoint["server_start"] for endpoint in endpoints.values())
        or len({endpoint["server_start"] for endpoint in endpoints.values()}) != len(endpoints)
        or sorted(assigned) != list(range(plan["parallel_workers"]))
    ):
        raise ValueError("endpoint assignment must partition the planned workers across distinct server starts")
    binding["endpoints"] = endpoints
    path = root / "reference_binding.json"
    if path.exists() and read_json(path) != binding:
        raise ValueError("the study is already bound to another reference")
    atomic_json(path, binding)


def qualification_path(root, endpoint):
    return root / ("parallel_audit.json" if endpoint == "fmi0" else "hpc_parallel_audit.json")


def qualify_parallel(root, endpoint="fmi0"):
    """Require every predefined concurrent audit observation, with matching answers and outcomes."""
    from scripts.analysis.repeatability import summarize

    verify_plan(root)
    binding = read_json(root / "reference_binding.json")
    assigned = binding["endpoints"][endpoint]
    workers = len(assigned["shards"])
    prefix = "parallel" if endpoint == "fmi0" else "hpc_parallel"
    parent = Path(binding["parent"])
    tests = read_json(parent / "repeatability_plan.json")["tests"]
    audits = []
    hardware = None
    for worker in range(workers):
        folder = parent / "endpoint_audits" / f"{prefix}_{worker}"
        state, result = read_json(folder / "phase.json"), read_json(folder / "result.json")
        if state.get("tests") != tests[worker::workers]:
            raise ValueError("concurrent audit subset changed")
        if not state.get("completed_at") or not result["agrees"]:
            raise ValueError("concurrent serving audit does not agree")
        if state["server_start"] != assigned["server_start"] or state["reference"] != binding["identity"]["cassette"]:
            raise ValueError("concurrent audit used another start or reference")
        if state["result"] != file_digest(folder / "result.json"):
            raise ValueError("concurrent audit result changed")
        if state["hardware"] != file_digest(folder / "hardware.json"):
            raise ValueError("concurrent audit hardware changed")
        captured = read_json(folder / "hardware.json")
        if hardware is not None and hardware != captured:
            raise ValueError("concurrent workers used different hardware metadata")
        hardware = captured
        if state["plan"] != file_digest(parent / "repeatability_plan.json"):
            raise ValueError("concurrent audit plan changed")
        observations = [read_json(p) for p in (folder / "observations").glob("*.json")]
        computed = summarize(observations, state["tests"], state["reps"])
        # JSON stores outcome tuples as lists; compare through the same serialization.
        computed = json.loads(json.dumps(computed))
        if any(result[key] != value for key, value in computed.items()):
            raise ValueError("concurrent audit observations changed")
        audits.append(dict(worker=worker, state=state, result=result))
    starts = [datetime.fromisoformat(a["state"]["started_at"]) for a in audits]
    ends = [datetime.fromisoformat(a["state"]["completed_at"]) for a in audits]
    if max(starts) >= min(ends):
        raise ValueError("concurrent audit workers did not overlap")
    log_path = parent / "server" / ("parallel-full.log" if endpoint == "fmi0" else "hpc-parallel-full.log")
    running = [int(n) for n in re.findall(r"Running:\s*(\d+) reqs", log_path.read_text(encoding="utf-8"))]
    if not running or max(running) != workers:
        raise ValueError("server log does not establish the full planned concurrent load")
    atomic_json(
        qualification_path(root, endpoint),
        {
            "plan": file_digest(root / "plan.json"),
            "binding": file_digest(root / "reference_binding.json"),
            "endpoint": endpoint,
            "server_start": assigned["server_start"],
            "shards": assigned["shards"],
            "hardware": hardware,
            "audits": audits,
            "server_log": file_digest(log_path),
            "max_running_requests": max(running),
        },
    )


def qualified_endpoint(root, binding, server_start, shard):
    """Require this worker's frozen endpoint and its matching concurrent qualification."""
    matches = [
        name
        for name, assigned in binding["endpoints"].items()
        if assigned["server_start"] == server_start and shard in assigned["shards"]
    ]
    if len(matches) != 1:
        raise ValueError("recording requires the audited server start assigned to this shard")
    endpoint = matches[0]
    path = qualification_path(root, endpoint)
    audit = read_json(path)
    assigned = binding["endpoints"][endpoint]
    if (
        audit["plan"] != file_digest(root / "plan.json")
        or audit["binding"] != file_digest(root / "reference_binding.json")
        or audit.get("endpoint") != endpoint
        or audit.get("server_start") != server_start
        or audit.get("shards") != assigned["shards"]
        or audit["max_running_requests"] != len(assigned["shards"])
    ):
        raise ValueError("concurrent serving qualification changed")
    return {"endpoint": endpoint, "qualification": path.name, "qualification_sha256": file_digest(path)}


def collection_inputs(root, parent, server_start, shard):
    """Validate the qualified start and fixed reference before any recording worker calls the model."""
    plan = verify_plan(root)
    binding = read_json(root / "reference_binding.json")
    if binding["plan"] != file_digest(root / "plan.json"):
        raise ValueError("reference is bound to another study plan")
    if binding["identity"] != baseline_identity(parent) or binding["parent"] != str(parent.resolve()):
        raise ValueError("the qualified reference changed")
    if binding["evidence"] != file_digest(parent / "evidence.json"):
        raise ValueError("reference control evidence changed")
    return plan, binding, qualified_endpoint(root, binding, server_start, shard)


def data_identity(root, roles):
    """Seal just the selected roles, so fitting cannot depend on later evaluation files."""
    plan = read_json(root / "plan.json")
    selected = {c["id"] for c in plan["cases"] if c["role"] in roles}
    binding = read_json(root / "reference_binding.json")
    paths = [root / "gptoss/inputs.json", root / "reference_binding.json"]
    if "calibration" in roles and (root / "fitting_exception.json").exists():
        paths.append(root / "fitting_exception.json")
    if "evaluation" in roles and (root / "evaluation_exception.json").exists():
        paths.append(root / "evaluation_exception.json")
    if (root / "serving_diagnostics.json").exists():
        paths.append(root / "serving_diagnostics.json")
    paths.extend(qualification_path(root, endpoint) for endpoint in binding["endpoints"])
    paths.extend(root / "gptoss/replays" / f"{mid}.json" for mid in sorted(selected))
    for worker in (root / "gptoss").glob("worker*"):
        meta = read_json(worker / "meta.json")
        if not set(meta["roles"]) <= set(roles):
            continue
        paths.append(worker / "meta.json")
        paths.extend((worker / "cases").glob("*.json"))
        paths.extend((worker / "attempts").glob("*.json"))
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def frozen_calibration(root):
    """Reject absent or altered fitting evidence before a held-out worker can collect outcomes."""
    path = root / "calibration.json"
    if not path.exists():
        raise ValueError("freeze calibration before collecting evaluation changes")
    fitted = read_json(path)
    if fitted["plan"] != file_digest(root / "plan.json") or fitted["binding"] != file_digest(
        root / "reference_binding.json"
    ):
        raise ValueError("calibration belongs to other inputs")
    if fitted["data"] != data_identity(root, {"learning", "calibration"}):
        raise ValueError("learning or calibration evidence changed after freezing")
    return fitted


def completeness_receipts(root, roles=None):
    """Return only the individual baseline-failing checkpoints and verified terminal errors in the amendment."""
    path = root / "fitting_exception.json"
    if not path.exists():
        return {}, {}
    amendment = read_json(path)
    if (
        amendment["original_plan_sha256"] != file_digest(root / "plan.json")
        or amendment["binding_sha256"] != file_digest(root / "reference_binding.json")
        or amendment["heldout_observations_at_approval"] != 0
    ):
        raise ValueError(
            "the completeness amendment belongs to another study or was recorded after held-out collection"
        )
    roles = set(roles or ROLES)
    receipts = []
    if "calibration" in roles:
        receipts.append(("calibration", amendment["fitting_missing"], amendment["terminal_error_journals_sha256"]))
    later = root / "evaluation_exception.json"
    if "evaluation" in roles and later.exists():
        item = read_json(later)
        if item["amendment_sha256"] != file_digest(path) or item["calibration_sha256"] != file_digest(
            root / "calibration.json"
        ):
            raise ValueError(
                "held-out missing-data receipt is not bound to the prospective amendment and frozen thresholds"
            )
        receipts.append(("evaluation", item["missing"], item["terminal_error_journals_sha256"]))
    binding = read_json(root / "reference_binding.json")
    reference = read_json(Path(binding["parent"]) / "evidence.json")["phases"]
    parallel = [read_json(qualification_path(root, endpoint)) for endpoint in binding["endpoints"]]
    assigned = {c["id"]: c["role"] for c in read_json(root / "plan.json")["cases"]}
    missing, terminals = {}, {}
    for role, rows, attempts in receipts:
        for row in rows:
            pair = row["variant"], row["test"]
            test = row["test"]
            concurrent = [
                a["result"]["labels"][test] for p in parallel for a in p["audits"] if test in a["result"]["labels"]
            ]
            if (
                assigned[pair[0]] != role
                or row["role"] != role
                or row["phase"] != "record"
                or row["valid_observations"]
                or row["baseline_passed"]
                or pair in missing
                or any(phase["labels"][test] for phase in reference.values())
                or not concurrent
                or any(concurrent)
                or file_digest(root / row["checkpoint"]) != row["checkpoint_sha256"]
            ):
                raise ValueError(f"unavailable pair does not qualify under the amendment: {pair}")
            missing[pair] = row["checkpoint_sha256"]
        terminals.update(attempts)
    return missing, terminals


def validate_recording(root, roles=None):
    """Check exact case assignments, cost journals, fresh audits and all visible-answer alternatives."""
    from scripts.analysis.scalability_report import recording

    plan = verify_plan(root)
    unavailable, terminals = completeness_receipts(root, roles)
    result = recording(root, "gptoss", plan, roles, unavailable=unavailable, terminal_attempts=terminals)
    counts = result["audit_answers"]
    if counts.get("differ", 0) or counts.get("known", 0) != counts.get("requests", 0):
        raise ValueError("a fresh replay-pair audit has different or unknown answers")
    if any(row["outcome_changed"] for row in result["audits"]):
        raise ValueError("a fresh replay-pair audit has a different outcome")
    answers = defaultdict(set)
    for worker in (root / "gptoss").glob("worker*"):
        meta = read_json(worker / "meta.json")
        if roles is not None and not set(meta["roles"]) <= set(roles):
            continue
        qualified = qualified_endpoint(
            root, read_json(root / "reference_binding.json"), meta["server_start"], meta["shard"]
        )
        if any(meta.get(key) != value for key, value in qualified.items()):
            raise ValueError("recording used another endpoint qualification")
        if "evaluation" in meta["roles"] and meta.get("calibration") != file_digest(root / "calibration.json"):
            raise ValueError("evaluation was not collected under the frozen calibration")
        for path in (worker / "cases").glob("*.json"):
            for observation in read_json(path)["observations"]:
                for key, alternatives in observation["answers"].items():
                    answers[key].update(alternatives)
    result["distinct_request_keys"] = len(answers)
    result["varying_request_keys"] = sorted(key for key, values in answers.items() if len(values) > 1)
    if result["varying_request_keys"] or result["outcome_disagreements"]:
        raise ValueError("recording does not establish exact repeatability; retain evidence and investigate")
    return result


def calibrate(root):
    """Fit once on completed calibration changes, using only the separate learning set."""
    from scripts.analysis.scalability_evaluate import load_batches

    path = root / "calibration.json"
    if path.exists():
        raise ValueError("calibration is already frozen; do not refit after collecting evaluation outcomes")
    plan = verify_plan(root)
    roles = {"learning", "calibration"}
    collection = validate_recording(root, roles)
    variants = {c["id"] for c in plan["cases"] if c["role"] in roles}
    unavailable, _ = completeness_receipts(root, roles)
    history, replays, catalog, _, _, earlier = load_batches(root, "gptoss", variants, unavailable=unavailable)
    if earlier:
        raise ValueError("the fresh reference must not inherit historical mutation outcomes")
    learn = sorted(c["id"] for c in plan["cases"] if c["role"] == "learning")
    calibration = sorted(c["id"] for c in plan["cases"] if c["role"] == "calibration")
    if any(not set(learn) <= set(history.training_variants(v)) for v in calibration):
        raise ValueError("learning sources overlap calibration")
    values = stop_values(history, replays, catalog, learn, calibration)
    groups = sorted({c["group"] for c in plan["cases"]})
    atomic_json(
        path,
        {
            "frozen_at": datetime.now(timezone.utc).isoformat(),
            "plan": file_digest(root / "plan.json"),
            "binding": file_digest(root / "reference_binding.json"),
            "data": data_identity(root, roles),
            **({"completeness_amendment": file_digest(root / "fitting_exception.json")} if unavailable else {}),
            "learn": learn,
            "variants": calibration,
            "alpha": plan["alpha"],
            "values": values,
            "thresholds": {
                group: threshold(values.get(group, []), plan["alpha"])
                if math.isfinite(threshold(values.get(group, []), plan["alpha"]))
                else None
                for group in groups
            },
            "collection": collection,
        },
    )
    print(f"Frozen calibration regression counts: { {g: len(values.get(g, [])) for g in groups} }", flush=True)


def evaluate(root):
    """Compare thresholds with identical ordering, coverage and confirmation on untouched evaluation changes."""
    from scripts.analysis.scalability_evaluate import evaluate as compare
    from scripts.analysis.scalability_evaluate import load_batches

    plan = verify_plan(root)
    fitted = frozen_calibration(root)
    collection = validate_recording(root)
    unavailable, _ = completeness_receipts(root)
    history, replays, catalog, _, _, earlier = load_batches(root, "gptoss", unavailable=unavailable)
    learn = fitted["learn"]
    heldout = sorted(c["id"] for c in plan["cases"] if c["role"] == "evaluation")
    if earlier or set(heldout) & set(learn + fitted["variants"]):
        raise ValueError("evaluation is not independent of learning and calibration")
    if any(not set(learn) <= set(history.training_variants(v)) for v in heldout):
        raise ValueError("learning overlaps evaluation sources")
    rows = []
    for policy in plan["policies"]:
        measured = compare(
            history,
            replays,
            catalog,
            heldout,
            lambda _: learn,
            values={"adaptive_bayes": fitted["values"]} if policy == "calibrated" else None,
            budgets=tuple(math.inf if b is None else b for b in plan["budgets"]),
            methods=plan["methods"],
            eps_clean=0.05 if policy == "fixed_0.05" else -math.inf,
            unavailable=unavailable,
        )
        rows.extend(
            {**row, "policy": policy, "group": group_of(history.changesets[row["variant"]])} for row in measured
        )
    if len(rows) != len(heldout) * len(plan["policies"]) * len(plan["budgets"]):
        raise ValueError("incomplete policy comparison")
    atomic_json(
        root / "evaluation.json",
        {
            "plan": fitted["plan"],
            "calibration": file_digest(root / "calibration.json"),
            "data": data_identity(root, set(ROLES)),
            "rows": rows,
            "collection": collection,
            "full_suite_tokens": history.total_cost(),
            "selector_seed": 0,
            "policy_settings": {"exhaustive": True, "coverage_floor": True, "confirmation": True},
            "oracle": "first observation for a passing test; two failures confirm a regression, "
            "otherwise the third observation decides; actual live tokens charged, replay stand-ins free",
            "labels": {
                c["id"]: {
                    "role": c["role"],
                    "group": c["group"],
                    "stratum": c["stratum"],
                    "revealing_tests": sorted(history.revealing_tests(c["id"])),
                    "replay_detected": any(history.baseline_pass_rate(t) >= 0.5 for t in replays.new_failures(c["id"])),
                }
                for c in plan["cases"]
            },
        },
    )


def aggregate(rows):
    clean = [r for r in rows if not r["is_regression"]]
    return {
        "changes": len(rows),
        "regressions": sum(r["is_regression"] for r in rows),
        "detected": sum(r["is_regression"] and r["detected"] for r in rows),
        "false_clean": [r["variant"] for r in rows if r["is_regression"] and r["verdict"] == "clean"],
        "false_alarms": [r["variant"] for r in rows if not r["is_regression"] and r["verdict"] == "regression"],
        "inconclusive": sum(r["verdict"] == "inconclusive" for r in rows),
        # With exhaustive fallback, "uninformative" with runnable tests left means none fits the remaining budget.
        "budget_exhausted": sum(
            r["verdict"] == "inconclusive" and r["budget"] is not None and r["reason"] in {"budget", "uninformative"}
            for r in rows
        ),
        "mean_live_tokens": statistics.mean(r["tokens"] for r in rows),
        "mean_cost_fraction": statistics.mean(r["cost_fraction"] for r in rows),
        "passing_mean_cost_fraction": statistics.mean(r["cost_fraction"] for r in clean) if clean else None,
    }


def previous_reference_audit(root):
    """Retain the failed later-start qualification without changing the historical study's evidence."""
    from scripts.analysis.repeatability import summarize

    plan = read_json(root / "plan.json")
    parent = Path(plan["source_parent"])
    folder = parent / "endpoint_audits/stopping_fmi0"
    state, result = read_json(folder / "phase.json"), read_json(folder / "result.json")
    if not state.get("completed_at") or state["result"] != file_digest(folder / "result.json"):
        raise ValueError("the previous-reference audit is incomplete or changed")
    if state["hardware"] != file_digest(folder / "hardware.json"):
        raise ValueError("previous-reference audit hardware changed")
    previous_plan = read_json(parent / "repeatability_plan.json")
    observations = [read_json(p) for p in (folder / "observations").glob("*.json")]
    computed = json.loads(json.dumps(summarize(observations, previous_plan["tests"], state["reps"])))
    if any(result[key] != value for key, value in computed.items()):
        raise ValueError("previous-reference audit observations changed")
    historical_evidence = Path("docs/results/gptoss8_exact/evidence.json")
    reference = read_json(historical_evidence)["phases"]["baseline"]
    if reference["phase"]["plan"] != state["plan"]:
        raise ValueError("historical controls describe another reference")
    alternatives = defaultdict(set)
    for row in observations:
        for key, values in row["answers"].items():
            alternatives[key].update(values)
    return {
        "state": state,
        "result": result,
        "hardware": read_json(folder / "hardware.json"),
        "historical_control_evidence": file_digest(historical_evidence),
        "server_log": None,
        "request_accounting": "complete client observations and request-cost journals; "
        "the attempted console-log archive failed before the next start replaced the remote log",
        "pass_fail_flips": sorted(t for t, passed in result["labels"].items() if passed != reference["labels"][t]),
        "varying_request_keys_within_start": sum(len(v) > 1 for v in alternatives.values()),
    }


def report(root, out):
    """Publish the sealed comparison and its limitations; retain all raw observations in the run folder."""
    plan = verify_plan(root)
    calibration, result = read_json(root / "calibration.json"), read_json(root / "evaluation.json")
    if result["calibration"] != file_digest(root / "calibration.json") or result["data"] != data_identity(
        root, set(ROLES)
    ):
        raise ValueError("evaluation inputs changed")
    binding = read_json(root / "reference_binding.json")
    reference = read_json(Path(binding["parent"]) / "evidence.json")
    parallel = [read_json(qualification_path(root, endpoint)) for endpoint in binding["endpoints"]]
    diagnostics = read_json(root / "serving_diagnostics.json") if (root / "serving_diagnostics.json").exists() else None
    amendment_path = root / "fitting_exception.json"
    amendment = read_json(amendment_path) if amendment_path.exists() else None
    later_path = root / "evaluation_exception.json"
    later = read_json(later_path) if later_path.exists() else None
    accounting_path = root / "recovery/final-accounting.json"
    accounting = read_json(accounting_path) if accounting_path.exists() else None
    if amendment and (not accounting or calibration.get("completeness_amendment") != file_digest(amendment_path)):
        raise ValueError("the amended study requires sealed thresholds and reconciled final costs")
    if accounting:
        if (
            accounting["server_start"] != binding["server_start"]
            or accounting["collection_paid_tokens"] != result["collection"]["paid_tokens"]
            or accounting["server_response_tokens"]
            != accounting["client_response_tokens"] + accounting.get("engine_only_error_tokens", 0)
            or any(file_digest(root / path) != digest for path, digest in accounting["evidence_sha256"].items())
        ):
            raise ValueError("the final server accounting does not match the recorded study")
    previous = previous_reference_audit(root)
    summaries = [
        {
            "policy": policy,
            "budget": budget,
            **aggregate([r for r in result["rows"] if r["policy"] == policy and r["budget"] == budget]),
        }
        for budget in plan["budgets"]
        for policy in plan["policies"]
    ]
    out.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(
        out.with_name("evidence.json"),
        {
            "plan": plan,
            "binding": binding,
            "reference": reference,
            "parallel_audits": parallel,
            "serving_diagnostics": diagnostics,
            "collection_accounting": accounting,
            "completeness_amendment": amendment,
            "heldout_missing_receipt": later,
            "analysis_code_sha256": {
                name: file_digest(Path(name))
                for name in (
                    "scripts/analysis/gptoss_stopping.py",
                    "scripts/analysis/scalability_evaluate.py",
                    "scripts/analysis/scalability_report.py",
                    "traceeval/experiment/replay_first.py",
                    "traceeval/experiment/stopping.py",
                )
            },
            "previous_reference_audit": previous,
            "calibration": calibration,
            "evaluation": result,
            "summaries": summaries,
        },
    )
    unlimited = {row["policy"]: row for row in summaries if row["budget"] is None}
    fixed, calibrated, disabled = (unlimited[name] for name in ("fixed_0.05", "calibrated", "no_early_stop"))
    replay_hits = sum(label["replay_detected"] for label in result["labels"].values() if label["role"] == "evaluation")
    lines = [
        "# GPT-OSS stopping calibration on new changes",
        "",
        f"Of {calibrated['changes']} held-out changes, {calibrated['regressions']} caused an observed regression. "
        f"Replay detected {replay_hits}, leaving {calibrated['regressions'] - replay_hits} for the stopping policies. "
        f"With no token cap, fixed 0.05 detected {fixed['detected']}, calibrated stopping detected "
        f"{calibrated['detected']}, and disabling early clean stopping detected {disabled['detected']}. "
        f"The three policies issued {len(fixed['false_clean'])}, {len(calibrated['false_clean'])}, and "
        f"{len(disabled['false_clean'])} incorrect clean verdicts, respectively. Their mean live costs per change "
        f"were {fixed['mean_live_tokens']:,.0f}, {calibrated['mean_live_tokens']:,.0f}, and "
        f"{disabled['mean_live_tokens']:,.0f} tokens. The budget table below includes all six finite limits.",
        "",
        "## Reference compatibility",
        "",
        "A later start under the earlier sequential, prefix-cache-off settings failed its fixed-reference "
        f"audit: {previous['result']['valid']}/{previous['result']['observations']} valid observations, "
        f"{previous['result']['comparison']['differ']} different answers to known requests, "
        f"{len(previous['pass_fail_flips'])} pass/fail flips and "
        f"{len(previous['result']['outcome_differences'])} complete-outcome differences. "
        "The earlier two-start controls and 43-change comparison remain finite historical evidence. "
        "Their mutation outcomes are not reused in this study. Matching model metadata alone did not establish "
        "compatibility. The raw failed audit is retained separately from the original evidence.",
        "",
        "## Protocol",
        "",
        "The study freezes 160 distinct generated sources before collecting their outcomes: 24 for learning, "
        "68 for stopping calibration and 68 for held-out evaluation. All are distinct from the earlier 43 "
        "hand-written sources. Sampling is balanced across operators within text, skill-step, code and "
        "configuration strata, with separate comment controls; intended labels never determine regression truth.",
        "",
        (
            f"Before changed-source live collection, an execution amendment increased concurrency from "
            f"{plan['execution_amendment']['previous_workers']} to {plan['parallel_workers']} client workers "
            "because the HPC GPU pair was unavailable. The original plan and source-membership hashes are "
            "retained; validation checks that the amendment changes only execution scheduling."
            if plan.get("execution_amendment")
            else "The collection worker count is fixed before changed-source live observations."
        ),
        "",
        "A fresh GPT-OSS-120B reference uses batch-invariant kernels, prefix caching disabled, temperature "
        "zero and tensor parallelism two. Reference, same-start and restart phases each make three full "
        "sequential passes. Each collection endpoint receives a further three passes, split across its assigned "
        "concurrent workers, before any changed source is recorded. The frozen assignment is "
        + ", ".join(f"{a['endpoint']}: {len(a['shards'])} workers" for a in parallel)
        + f" ({plan['parallel_workers']} total). These finite controls do not certify future requests.",
        "",
        "Reached pairs receive two runs behind the fixed baseline cassette, with a third if complete outcomes "
        "differ. Baseline-known requests are cached; new requests are sent live on every repetition. Unreached "
        "pairs are replay stand-ins. Twenty preselected replayed pairs receive two fully fresh audit runs. "
        "Request journals retain paid attempts, invalid observations and unresolved requests.",
        "",
        "Only the 24 learning changes fit the method's sensitivities. The existing per-group rule fits its "
        "10% nominal miss-rate threshold on the 68 calibration changes, freezes it, and only then permits "
        "live collection of the evaluation changes. CPU replay preparation cannot change the frozen split. "
        "A group with fewer than nine eligible calibration regressions "
        "gets no early clean stopping. No historical outcomes or thresholds are transferred to the new reference.",
        "",
        "All three policies use exact Bayesian ordering, exhaustive fallback, the same coverage floor and "
        "failure confirmation. `fixed_0.05` holds the clean threshold at 0.05 under those common settings; "
        "it is not a rerun of the earlier shipped-default comparison. `no_early_stop` disables the clean "
        "threshold; all other termination rules remain the same. Policy evaluation is offline on the same "
        "recorded observations, "
        "with selector seed zero. Collection and control costs are separate from policy costs.",
        "",
        "## Calibration",
        "",
        "| Change group | Eligible calibration regressions | Threshold |",
        "|---|---:|---:|",
    ]
    for group, tau in calibration["thresholds"].items():
        label = "disabled" if tau is None else f"{tau:.8g}"
        lines.append(f"| {group} | {len(calibration['values'].get(group, []))} | {label} |")
    if amendment:
        missing = result["collection"].get("unavailable_reached_pairs", [])
        fitting_missing = amendment["fitting_missing"]
        counts = result["collection"]["eligibility_by_role"]
        lines += [
            "",
            "## Completeness amendment",
            "",
            f"The study recorded approval at {amendment['approved_at_recorded_utc']} before freezing thresholds "
            "and before any held-out observations. Two calibration changes had no valid observation for "
            "`WF4-01`. This test failed the baseline, same-start, restart and concurrent controls. Each source "
            "returned the same server error on three attempts, including one in isolation. Both sources retain "
            "their assigned calibration role. The two test outcomes are recorded as missing. "
            "[Dated amendment and source hashes](completeness_amendment.json).",
            "",
            "| Split | Policy-eligible reached pairs completed / planned | Fresh audit pairs completed / planned |",
            "|---|---:|---:|",
        ]
        for role in ROLES:
            c = counts[role]
            lines.append(
                f"| {role} | {c['eligible_complete']:,} / {c['eligible_planned']:,} | "
                f"{c['audits_complete']} / {c['audits_planned']} |"
            )
        lines += [
            "",
            f"The original all-pairs schedule has {len(missing)} unavailable reached pairs, "
            f"{len(fitting_missing)} in calibration and {len(missing) - len(fitting_missing)} in held-out evaluation. "
            "Every policy-eligible pair and fresh audit met the original observation rule. "
            "[Fitting checkpoint and receipts](collection.md).",
            "",
            "| Split | Change | Test | Valid observations |",
            "|---|---|---|---:|",
        ]
        for item in fitting_missing + (later["missing"] if later else []):
            lines.append(f"| {item['role']} | `{item['variant']}` | `{item['test']}` | {item['valid_observations']} |")
    lines += [
        "",
        "## Observed changes",
        "",
        "The counts below include regressions settled by replay. Only regressions still open after "
        "replay can expose an early clean-stop error.",
        "",
        "| Split | Changes | Regressions | Detected by replay |",
        "|---|---:|---:|---:|",
    ]
    for role in ROLES:
        labelled = [v for v in result["labels"].values() if v["role"] == role]
        lines.append(
            f"| {role} | {len(labelled)} | {sum(bool(v['revealing_tests']) for v in labelled)} | "
            f"{sum(v['replay_detected'] for v in labelled)} |"
        )
    controls = [label for label in result["labels"].values() if label["stratum"] == "control"]
    lines += [
        "",
        f"The {len(controls)} comment-only controls were intended to pass. "
        f"{sum(bool(label['revealing_tests']) for label in controls)} showed an observed regression. "
        + " ".join(
            f"In {role}, {sum(not label['revealing_tests'] for label in controls if label['role'] == role)} "
            f"of {sum(label['role'] == role for label in controls)} controls passed."
            for role in ("calibration", "evaluation")
        )
        + " "
        "The other generated changes have no assigned pass/fail label. Their observed labels come from "
        "test outcomes on the fresh reference and changed source.",
        "",
        "## Held-out comparison",
        "",
        "Costs are mean percentages of one full baseline suite, including replay-only decisions. The all-change "
        "mean covers all 68 held-out sources; the passing-change mean covers sources with no observed regression. "
        "Cached requests cost no live tokens; confirmation costs are included.",
        "",
        "Budget exhaustion counts inconclusive checks that ran out of budget or could afford none of the "
        "remaining tests under exhaustive fallback. The mean live token count covers all held-out changes.",
        "",
        "| Budget | Policy | Regressions detected | Incorrect clean | False alarms | Inconclusive | "
        "Budget exhausted | Mean live tokens | Mean suite cost, all / passing |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in summaries:
        budget = "unlimited" if row["budget"] is None else f"{row['budget']:.0%}"
        passing = row["passing_mean_cost_fraction"]
        passing_cost = "n/a" if passing is None else f"{100 * passing:.2f}%"
        lines.append(
            f"| {budget} | {row['policy']} | {row['detected']}/{row['regressions']} | "
            f"{len(row['false_clean'])} | {len(row['false_alarms'])} | {row['inconclusive']} | "
            f"{row['budget_exhausted']} | {row['mean_live_tokens']:,.0f} | "
            f"{100 * row['mean_cost_fraction']:.2f}% / {passing_cost} |"
        )
    lines += [
        "",
        "At unlimited budget, these group counts separate stopping errors from budget exhaustion. "
        "A group without enough calibration regressions has its calibrated early stop disabled.",
        "",
        "| Change group | Policy | Regressions detected | Incorrect clean | Inconclusive |",
        "|---|---|---:|---:|---:|",
    ]
    for group in sorted(calibration["thresholds"]):
        for policy in plan["policies"]:
            rows = [r for r in result["rows"] if r["budget"] is None and r["policy"] == policy and r["group"] == group]
            if not rows:
                continue
            measured = aggregate(rows)
            lines.append(
                f"| {group} | {policy} | {measured['detected']}/{measured['regressions']} | "
                f"{len(measured['false_clean'])} | {measured['inconclusive']} |"
            )
    lines += ["", "Incorrect clean verdicts at unlimited budget:", ""]
    for row in summaries:
        if row["budget"] is None:
            names = ", ".join(f"`{name}`" for name in row["false_clean"]) or "none"
            lines.append(f"- `{row['policy']}`: {names}.")
    if diagnostics:
        lines += [
            "",
            "## Excluded serving controls",
            "",
            diagnostics["interpretation"],
            "",
            "| Control | Valid observations | Different known answers | Pass/fail flips |",
            "|---|---:|---:|---:|",
        ]
        for audit in diagnostics["audits"]:
            observed = audit["result"]
            lines.append(
                f"| {audit['name']} | {observed['valid']}/{observed['observations']} | "
                f"{observed['comparison']['differ']}/{observed['comparison']['known']} | "
                f"{len(observed['pass_fail_flips'])} |"
            )
    lines += ["", "## Recording and control costs", "", "| Evidence | Observations | Paid tokens |", "|---|---:|---:|"]
    for phase, data in reference["phases"].items():
        lines.append(f"| Fresh reference: {phase} | {data['observations']} | {data['paid_tokens']:,.0f} |")
    for audit in parallel:
        lines.append(
            f"| Concurrent serving audit: {audit['endpoint']} | "
            f"{sum(a['result']['observations'] for a in audit['audits'])} | "
            f"{sum(a['result']['paid_tokens'] for a in audit['audits']):,.0f} |"
        )
    if diagnostics:
        for audit in diagnostics["audits"]:
            observed = audit["result"]
            lines.append(
                f"| {audit['name']} (excluded) | {observed['observations']} | {observed['paid_tokens']:,.0f} |"
            )
    rec = result["collection"]
    lines.append(
        f"| Reached-pair collection | {rec['record_observations']} | {rec['tokens_by_phase']['record']:,.0f} |"
    )
    lines.append(f"| Fully fresh replay-pair audits | {len(rec['audits'])} | {rec['tokens_by_phase']['audit']:,.0f} |")
    lines.append(
        f"| Earlier-reference compatibility audit (failed) | {previous['result']['observations']} | "
        f"{previous['result']['paid_tokens']:,.0f} |"
    )
    if accounting:
        interrupted = read_json(root / "recovery/initial-interruptions.json")
        lines += [
            "",
            f"The first collection launch stopped during {len(interrupted['original_events'])} attempts. "
            f"It returned {interrupted['additional_completed_responses']} responses costing "
            f"{interrupted['additional_response_tokens']:,.0f} tokens and produced no valid observations. "
            "The original journals and reconciliation are archived. Collection resumed in the original shards "
            "on the same server start, with staggered worker launches.",
            "",
            f"On this start the server logged {accounting['server_successful_posts']:,} successful HTTP responses "
            f"and {accounting.get('server_terminal_http_errors', 0)} terminal HTTP errors. The two reference "
            f"controls plus fitting and held-out collection returned {accounting['client_response_tokens']:,} "
            f"tokens to clients. The engine measured {accounting.get('engine_only_error_tokens', 0):,} additional "
            f"tokens on failed responses. Completed-request usage totaled {accounting['server_response_tokens']:,}. "
            "Work cancelled before an engine request finished falls outside these counters.",
        ]
    lines += [
        "",
        f"Collection covers {rec['record_pairs']:,} reached pairs. Paid retry or recovery tokens: "
        f"{rec['retry_or_recovery_tokens']:,.0f}; unresolved request costs: {rec['unknown_cost_attempts']}. "
        "The concurrent-control logs observed these peak running-request counts: "
        + ", ".join(f"{a['endpoint']}: {a['max_running_requests']}" for a in parallel)
        + ". "
        "The earlier failed audit has complete client journals, but its console-log archive failed before "
        "the next start replaced the remote log; no independent server-log request reconciliation is claimed for it.",
        "",
        "## Limits",
        "",
        "This is one synthetic application and a stratified sample of source edits. The formal rule "
        "assumes exchangeable calibration and future regressions within a group; a nominal 10% target "
        "is not a measured production guarantee. Passing comment controls and semantically similar "
        "edits limit independence beyond the distinct source hashes. Replayed stand-ins are not "
        "independent live validation of every changed source. Full per-change labels, false-clean ids, "
        "threshold evidence, paid collection costs and audits are retained in the adjacent evidence file.",
        "The earlier 43-change comparison uses another reference and another set of changes. Only the "
        "three policies within this new held-out comparison isolate the stopping-rule choice.",
        "",
    ]
    out.write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare", "bind", "qualify-parallel", "calibrate", "evaluate", "report"])
    parser.add_argument("--root", type=Path, default=Path("runs/gptoss_stopping"))
    parser.add_argument("--source-parent", type=Path, default=Path("runs/gptoss8_exact"))
    parser.add_argument("--parent", type=Path, default=Path("runs/gptoss_stopping/reference"))
    parser.add_argument("--seed", type=int, default=20261202)
    parser.add_argument("--endpoint", choices=["fmi0", "hpc"], default="fmi0")
    parser.add_argument("--out", type=Path, default=Path("docs/results/gptoss_stopping/report.md"))
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.root, args.source_parent, args.seed)
    elif args.command == "bind":
        bind_reference(args.root, args.parent)
    elif args.command == "qualify-parallel":
        qualify_parallel(args.root, args.endpoint)
    elif args.command == "calibrate":
        calibrate(args.root)
    elif args.command == "evaluate":
        evaluate(args.root)
    else:
        report(args.root, args.out)


if __name__ == "__main__":
    main()
