"""Calibrate on frozen sparse-fault batches, then evaluate untouched batches and audit the evidence.

Calibration is saved separately before evaluation. Historical member outcomes select the candidate pool
only; fitting uses the frozen, alias-purged parent variants. The nominal target is not a production bound.
"""

import argparse
import hashlib
import math
import statistics
from collections import Counter
from pathlib import Path

from scalability_evaluate import BUDGETS, METHODS, evaluate, load_batches
from scalability_report import recording

from traceeval.experiment.generations import atomic_json, baseline_identity, read_json
from traceeval.experiment.manifest import catalog_digest, selection_digest, tree_digest
from traceeval.experiment.refresh import outcome
from traceeval.experiment.stopping import group_of, stop_values, threshold


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_plan(root, model):
    plan = read_json(root / "plan.json")
    assert plan["selection"] == selection_digest() and plan["catalog"] == catalog_digest()
    assert plan["parents"][model]["identity"] == baseline_identity(plan["parents"][model]["path"])
    for case in plan["cases"]:
        assert case["source"] == tree_digest(root / "sources" / case["id"] / "sut")
    parts = {role: {c["id"] for c in plan["cases"] if c["role"] == role} for role in ("calibration", "evaluation")}
    assert len(parts["calibration"]) == len(parts["evaluation"]) == 24
    member_sets = {
        role: set().union(*(set(c["members"]) for c in plan["cases"] if c["role"] == role)) for role in parts
    }
    assert not member_sets["calibration"] & member_sets["evaluation"]
    return plan, parts


def calibration_identity(root, model, variants):
    digest = hashlib.sha256()
    paths = [root / model / "replays" / f"{variant}.json" for variant in sorted(variants)]
    for path in (root / model).glob("worker*/cases/*.json"):
        part = read_json(path)
        if part["phase"] == "record" and part["variant"] in variants:
            assert part["complete"] and 2 <= len(part["observations"]) <= 3
            paths.append(path)
    for path in sorted(paths):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def calibrate(root, model):
    out = root / f"{model}_calibration.json"
    if out.exists():
        raise ValueError("calibration is already frozen; do not refit after viewing held-out outcomes")
    plan, parts = verify_plan(root, model)
    history, replays, catalog, members, _, earlier = load_batches(root, model, parts["calibration"])
    learn = plan["training"][model]
    assert set(learn) <= set(earlier)
    assert all(set(learn) <= set(history.training_variants(v)) for v in members)
    values = {
        name: stop_values(history, replays, catalog, learn, sorted(parts["calibration"]), name) for name in METHODS
    }
    atomic_json(
        out,
        {
            "model": model,
            "plan": file_hash(root / "plan.json"),
            "selection": plan["selection"],
            "parent": plan["parents"][model]["identity"],
            "learn": learn,
            "alpha": 0.1,
            "variants": sorted(parts["calibration"]),
            "observations": calibration_identity(root, model, parts["calibration"]),
            "values": values,
            "thresholds": {
                name: {g: threshold(v, 0.1) if math.isfinite(threshold(v, 0.1)) else None for g, v in groups.items()}
                for name, groups in values.items()
            },
        },
    )
    print(
        f"froze {model} calibration: "
        + str({n: {g: len(v) for g, v in groups.items()} for n, groups in values.items()}),
        flush=True,
    )


def heldout(root, model):
    plan, parts = verify_plan(root, model)
    calibrated = read_json(root / f"{model}_calibration.json")
    assert calibrated["plan"] == file_hash(root / "plan.json")
    assert calibrated["observations"] == calibration_identity(root, model, parts["calibration"])
    assert calibrated["learn"] == plan["training"][model] and calibrated["alpha"] == 0.1
    history, replays, catalog, members, groups, earlier = load_batches(root, model)
    learn = calibrated["learn"]
    assert set(learn) <= set(earlier) and not set(learn) & set(members)
    assert all(set(learn) <= set(history.training_variants(v)) for v in members)
    assert all(group_of(history.changesets[v]) == "text the model reads" for v in members)
    rows = []
    for policy, values in (("calibrated", calibrated["values"]), ("no_early_stop", None)):
        measured = evaluate(
            history,
            replays,
            catalog,
            sorted(parts["evaluation"]),
            lambda _: learn,
            values,
            groups=groups,
            budgets=(*BUDGETS, math.inf),
        )
        rows.extend({**row, "policy": policy} for row in measured)
    atomic_json(
        root / f"{model}_sparse_evaluation.json",
        {
            "model": model,
            "plan": calibrated["plan"],
            "calibration": file_hash(root / f"{model}_calibration.json"),
            "rows": rows,
        },
    )


def summarize(rows):
    return {
        "batches": len(rows),
        "regressions": sum(r["is_regression"] for r in rows),
        "detected": sum(r["is_regression"] and r["detected"] for r in rows),
        "false_clean": sum(r["is_regression"] and r["verdict"] == "clean" for r in rows),
        "false_alarms": sum(not r["is_regression"] and r["verdict"] == "regression" for r in rows),
        "inconclusive": sum(r["verdict"] == "inconclusive" for r in rows),
        "mean_cost_fraction": statistics.mean(r["cost_fraction"] for r in rows),
        "clean_mean_cost_fraction": statistics.mean([r["cost_fraction"] for r in rows if not r["is_regression"]])
        if any(not r["is_regression"] for r in rows)
        else None,
        "reasons": dict(Counter(r["reason"] for r in rows)),
    }


def endpoint_audits(root, model, serving, directory, labels):
    """Validate fresh endpoint checks separately from the study's preselected end audits."""
    stages = []
    for stage in labels:
        folder = root / directory / stage
        data = read_json(folder / "result.json")
        assert data["stage"] == stage
        assert data["serving"] == serving
        assert data["parent"] == baseline_identity(read_json(root / "qwen/inputs.json")["parent"])
        events = [read_json(p) for p in (folder / "attempts").glob("*.json")]
        assert all(e["state"] != "in_flight" and not e["pending_request"] for e in events)
        assert data["paid_tokens"] == sum(e["tokens"] for e in events)
        assert len(data["pairs"]) == 3 and len(data["observations"]) == 6
        assert data["paid_tokens"] >= sum(o["record"]["live_tokens"] for o in data["observations"])
        assert Counter((o["variant"], o["test"]) for o in data["observations"]) == {
            tuple(pair): 2 for pair in data["pairs"]
        }
        counts = Counter()
        for obs in data["observations"]:
            assert not obs["reason"] and not obs["pending_request"]
            assert obs["record"]["source"] == "fresh"
            assert obs["source"] == tree_digest(root / "sources" / obs["variant"] / "sut")
            replay = read_json(root / model / "replays" / f"{obs['variant']}.json")
            row = next(r for r in replay if r["test_id"] == obs["test"])
            assert row["replayed"] and outcome(obs["record"]) == outcome(row)
            assert obs["comparison"]["known"] == obs["comparison"]["requests"] > 0
            assert not obs["comparison"]["differ"]
            counts.update(obs["comparison"])
        stages.append({k: data[k] for k in ("stage", "at", "endpoint", "paid_tokens", "pairs")})
        stages[-1].update(observations=6, comparison=dict(counts), changed_outcomes=0)
    return stages


def handoff_audits(root, model, serving):
    """Retain the first Qwen endpoint move and its separate audit cost."""
    path = root / "qwen_handoff.json"
    if model != "qwen" or not path.exists():
        return None
    checkpoint = read_json(path)
    assert checkpoint["unknown_cost_attempts"] == 0
    stages = endpoint_audits(root, model, serving, "handoff_audit", ("before", "after"))
    assert stages[0]["pairs"] == stages[1]["pairs"]
    assert checkpoint["at"] <= stages[0]["at"] <= stages[1]["at"]
    return {"checkpoint": checkpoint, "stages": stages, "paid_tokens": sum(s["paid_tokens"] for s in stages)}


def completion_audits(root, model, serving):
    """Check the later four-endpoint assignment without moving or refitting calibration evidence."""
    path = root / model / "schedule-r1.json"
    if not path.exists():
        return None
    schedule = read_json(path)
    assert model == schedule["model"] == "qwen"
    assert schedule["plan"] == file_hash(root / "plan.json")
    assert schedule["calibration"] == file_hash(root / "qwen_calibration.json")
    assert len(schedule["workers"]) == len(schedule["endpoints"]) == 4
    completed = set()
    for checkpoint in schedule["checkpoints"]:
        assert checkpoint["unknown_cost_attempts"] == 0 and checkpoint["at"] <= schedule["at"]
        worker = root / model / checkpoint["worker"]
        cases = [read_json(p) for p in (worker / "cases").glob("*.json")]
        events = [read_json(p) for p in (worker / "attempts").glob("*.json")]
        assert len(cases) == checkpoint["cases"] and len(events) == checkpoint["attempts"]
        assert sum(e["tokens"] for e in events) == checkpoint["paid_tokens"]
        completed.update((c["variant"], c["test"], c["phase"]) for c in cases)
    assert completed == {tuple(job) for job in schedule["completed"]}
    audits = endpoint_audits(root, model, serving, "additional_endpoints", ("hpc0", "hpc1"))
    assert audits[0]["pairs"] == audits[1]["pairs"]
    assert all(a["at"] <= schedule["at"] for a in audits)
    return {"schedule": schedule, "audits": audits, "paid_tokens": sum(a["paid_tokens"] for a in audits)}


def report(root, out):
    hardware = read_json(root / "hardware.json")
    assert len({d["uuid"] for d in hardware["devices"]}) == 4
    models = []
    for model in ("gemma", "qwen"):
        plan, parts = verify_plan(root, model)
        rec = recording(root, model, plan)
        handoff = handoff_audits(root, model, rec["serving"])
        completion = completion_audits(root, model, rec["serving"])
        assert rec["audit_answers"]["known"] == rec["audit_answers"]["requests"]
        assert not rec["audit_answers"]["differ"] and not any(a["outcome_changed"] for a in rec["audits"])
        for case in rec["cases"]:
            case.pop("new_failures_relative_to_members")  # Some background members were not recorded alone.
            frozen = next(c for c in plan["cases"] if c["id"] == case["variant"])
            case.update(role=frozen["role"], fault=frozen["fault"], prose=frozen["prose"])
        calibrated = read_json(root / f"{model}_calibration.json")
        measured = read_json(root / f"{model}_sparse_evaluation.json")
        assert measured["plan"] == calibrated["plan"] == file_hash(root / "plan.json")
        assert measured["calibration"] == file_hash(root / f"{model}_calibration.json")
        assert calibrated["observations"] == calibration_identity(root, model, parts["calibration"])
        rows = measured["rows"]
        assert len(rows) == 24 * len(METHODS) * 2 * (len(BUDGETS) + 1)
        for row in rows:
            assert row["variant"] in parts["evaluation"] and row["learn"] == plan["training"][model]
            observed = next(c for c in rec["cases"] if c["variant"] == row["variant"])
            assert row["is_regression"] == bool(observed["revealing_tests"])
        summaries = [
            {
                "budget": budget,
                "strategy": method,
                "policy": policy,
                **summarize([r for r in rows if (r["budget"], r["strategy"], r["policy"]) == (budget, method, policy)]),
            }
            for budget in (*BUDGETS, None)
            for method in METHODS
            for policy in ("calibrated", "no_early_stop")
        ]
        models.append(
            {
                "model": model,
                "recording": rec,
                "handoff": handoff,
                "completion": completion,
                "calibration": calibrated,
                "summaries": summaries,
                "rows": rows,
            }
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(out.with_name("evidence.json"), {"plan": plan, "hardware": hardware, "models": models})
    lines = [
        "# Calibration on larger batches with sparse faults",
        "",
        "The frozen study has 48 batches per model: 24 for calibration and 24 held out for evaluation. "
        "Each split has 16 earlier-recorded fault candidates and eight intended-clean candidates, balanced "
        "between 12 and 24 changed components. Every batch contains a broad return-expression refactor and "
        "one prose rewrapping; fault candidates add one generated mutation. These are two or three changelists "
        "per batch, not a sampled production day. All new outcomes are retained.",
        "",
        "Earlier generated outcomes select candidate faults and previously passing prose edits only. "
        "The models fit on 42 exact-serving parent changes; they never fit on these new batches or their "
        "member outcomes. The duplicate-source alias `config_retries_0` is excluded as well as named members. "
        "Calibration and evaluation have disjoint fault and prose members. The held-out prose families create "
        "a distribution shift; a nominal 10% calibration target is not a validated production miss-rate bound.",
        "",
        "Each method gets its own threshold from calibration regressions; insufficient evidence disables "
        "early stopping. Thresholds are saved separately before evaluation. All policies use the coverage floor "
        "and failure confirmation on the same recorded outcomes. A risk threshold cannot yield a clean verdict "
        "when the budget leaves attainable coverage unfinished. Infinite allowance isolates stopping errors "
        "from budget exhaustion. Finite budgets gate estimated next-test cost; actual cost and confirmation "
        "can overrun them. A replayed case uses no model tokens.",
        "",
        "## Calibration",
        "",
        "| Model | Method | Regression scores | Threshold |",
        "|---|---|---|---|",
    ]
    for model in models:
        for method in METHODS:
            values = model["calibration"]["values"][method].get("text the model reads", [])
            tau = threshold(values, 0.1)
            lines.append(
                f"| {model['model']} | {method} | {len(values)} | "
                + (f"{tau:.6g}" if math.isfinite(tau) else "disabled")
                + " |"
            )
    lines += [
        "",
        "## Intended candidates and observed outcomes",
        "",
        "Candidate labels come from earlier recordings; the new recordings determine the outcomes below. "
        "A passing control that now fails remains in its original split and counts as a regression.",
        "",
        "| Model | Split | Components | Intended-clean: observed clean / total | "
        "One-fault candidates: observed regressions / total |",
        "|---|---|---|---|---|",
    ]
    for model in models:
        for role in ("calibration", "evaluation"):
            for size in (12, 24):
                cases = [c for c in model["recording"]["cases"] if (c["role"], c["components"]) == (role, size)]
                controls = [c for c in cases if c["fault"] is None]
                faults = [c for c in cases if c["fault"] is not None]
                lines.append(
                    f"| {model['model']} | {role} | {size} | "
                    f"{sum(not c['revealing_tests'] for c in controls)} / {len(controls)} | "
                    f"{sum(bool(c['revealing_tests']) for c in faults)} / {len(faults)} |"
                )
    lines += [
        "",
        "## Held-out evaluation without a token limit",
        "",
        "Costs are means as percentages of one baseline suite. The clean-cost column includes only "
        "batches with no observed regression; it does not use the candidates' intended labels.",
        "",
        "| Model | Method | Policy | Detected / regressions | False clean | False alarms | Inconclusive | "
        "Mean cost | Clean mean cost |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for model in models:
        for row in model["summaries"]:
            if row["budget"] is not None:
                continue
            clean = row["clean_mean_cost_fraction"]
            lines.append(
                f"| {model['model']} | {row['strategy']} | {row['policy']} | "
                f"{row['detected']} / {row['regressions']} | {row['false_clean']} | {row['false_alarms']} | "
                f"{row['inconclusive']} | {100 * row['mean_cost_fraction']:.2f}% | "
                + (f"{100 * clean:.2f}%" if clean is not None else "n/a")
                + " |"
            )
    for model in models:
        for method in METHODS:
            pair = {
                policy: {
                    r["variant"]: r
                    for r in model["rows"]
                    if (r["budget"], r["strategy"], r["policy"]) == (None, method, policy)
                }
                for policy in ("calibrated", "no_early_stop")
            }
            misses = [
                r
                for r in pair["calibrated"].values()
                if r["is_regression"] and r["verdict"] == "clean" and r["reason"] == "clean"
            ]
            for miss in misses:
                reference = pair["no_early_stop"][miss["variant"]]
                lines += [
                    "",
                    f"**Early-stop miss:** {model['model']} / `{method}` calls `{miss['variant']}` clean "
                    f"after {len(miss['tests'])} tests and {100 * miss['cost_fraction']:.2f}% of a suite, "
                    f"leaving {len(miss['remaining'])} runnable tests untested. The attainable coverage floor "
                    "is complete. With early stopping disabled, it "
                    + (
                        f"detects the regression on `{reference['tests'][-1]}` after "
                        f"{len(reference['tests'])} tests and {100 * reference['cost_fraction']:.2f}% of a suite."
                        if reference["detected"]
                        else "also fails to detect the regression."
                    ),
                ]
            if len(misses) == 1 and all(
                r["tokens"] == pair["no_early_stop"][v]["tokens"] and r["tests"] == pair["no_early_stop"][v]["tests"]
                for v, r in pair["calibrated"].items()
                if v != misses[0]["variant"]
            ):
                lines += [
                    "",
                    "Every other held-out check for this method has unchanged execution and cost. Its entire "
                    "mean-cost reduction therefore comes from the missed regression, not cheaper successful "
                    "checks. The threshold is retained as frozen; this result does not justify changing the default.",
                ]
    lines += [
        "",
        "## Finite-budget comparison",
        "",
        "At a 10% nominal suite budget, inconclusive outcomes remain distinct from false clean verdicts. "
        "All six finite budgets, from 2% through 100%, are retained in the evidence file.",
        "",
        "| Model | Method | Policy | Detected / regressions | False clean | Inconclusive | Mean cost |",
        "|---|---|---|---|---|---|---|",
    ]
    for model in models:
        for row in model["summaries"]:
            if row["budget"] == 0.1:
                lines.append(
                    f"| {model['model']} | {row['strategy']} | {row['policy']} | "
                    f"{row['detected']} / {row['regressions']} | {row['false_clean']} | {row['inconclusive']} | "
                    f"{100 * row['mean_cost_fraction']:.2f}% |"
                )
    lines += [
        "",
        "## Recording and fresh audit",
        "",
        "| Model | Reached pairs / valid observations | Paid collection tokens | "
        "Planned audit requests / different answers | Changed planned audit outcomes |",
        "|---|---|---|---|---|",
    ]
    for model in models:
        rec = model["recording"]
        paid = rec["paid_tokens"] + (model["handoff"]["paid_tokens"] if model["handoff"] else 0)
        paid += model["completion"]["paid_tokens"] if model["completion"] else 0
        lines.append(
            f"| {model['model']} | {rec['record_pairs']} / {rec['record_observations']} | "
            f"{paid:,.0f} | {rec['audit_answers']['requests']} / "
            f"{rec['audit_answers']['differ']} | {sum(a['outcome_changed'] for a in rec['audits'])} / "
            f"{len(rec['audits'])} |"
        )
    for model in models:
        if model["handoff"]:
            extra = model["handoff"]
            requests = sum(s["comparison"]["requests"] for s in extra["stages"])
            lines += [
                "",
                "After Gemma finished, Qwen's HPC worker resumed on fmi0's freed GPU, avoiding the "
                "HPC time limit. Its checkpoint had no in-flight request or unknown cost; sources, sharding, "
                "serving metadata and settings remained the same. The same three preselected replay pairs "
                "were each audited twice before and after the move: "
                f"all {requests} fresh answers matched, with no changed outcome across 12 observations. "
                f"These extra checks cost {extra['paid_tokens']:,.0f} tokens, included in the paid total above. "
                "The planned Qwen end audits were collected after all scheduling changes. Hardware transitions and "
                "the separate audit evidence are retained in the evidence file.",
            ]
        if model["completion"]:
            extra = model["completion"]
            schedule = extra["schedule"]
            requests = sum(a["comparison"]["requests"] for a in extra["audits"])
            lines += [
                "",
                f"The longer Qwen evaluation later resumed on all four GPUs: {len(schedule['completed'])} "
                "completed cases stayed in their original folders, and the remaining "
                f"{sum(len(w) for w in schedule['workers'])} cases were assigned once each to four disjoint "
                "queues. Both original workers stopped between complete cases with known costs. The source "
                "plan and calibration hash remained unchanged. Before either added HPC endpoint recorded "
                "evaluation cases, three preselected replay pairs were each audited twice there: "
                f"all {requests} fresh answers matched, with no changed outcome across 12 observations. "
                f"The extra {extra['paid_tokens']:,.0f} audit tokens are included above; the frozen "
                "assignments and checkpoint evidence are retained alongside the results.",
            ]
    lines += [
        "",
        "Four H100 GPUs initially hosted two endpoints per model, each recording one case at a time "
        "with prefix caching disabled, two valid "
        "observations per reached case and a third on outcome disagreement. Twenty replayed pairs per model "
        "were audited twice using fresh calls. The bare client/tokenizer is reused, while requests, token "
        "meters and budgets remain separate. Collection totals include repetitions, audits and retries; "
        "they are separate from policy costs. No unknown request cost is accepted.",
        "",
        "## Interpretation and reproduction",
        "",
        "This controlled sample separates sparse faults from the earlier many-fault combinations. It "
        "does not establish performance on real changelist histories or other applications. A prose edit "
        "that passed previously can fail in a new batch, so intended-clean and observed-clean counts can "
        "differ. Repeated observations support the recorded oracle; sampled audits do not prove all future "
        "answers repeat. The original exact selector remains the default.",
        "",
        "`scripts/analysis/sparse_batches.py` freezes sources and splits; `scalability_live.py` prepares "
        "replays and records; `sparse_evaluate.py calibrate`, `evaluate`, and `report` freeze thresholds, "
        "evaluate the held-out split, and validate publication. Adjacent `evidence.json` retains all "
        "members, source identities, threshold scores, trajectories, budget comparisons and compact audits. "
        "Raw observations and request-cost journals are under `runs/sparse_batches/`.",
        "",
    ]
    out.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["calibrate", "evaluate", "report"])
    parser.add_argument("--root", type=Path, default=Path("runs/sparse_batches"))
    parser.add_argument("--model", choices=["gemma", "qwen"])
    parser.add_argument("--out", type=Path, default=Path("docs/results/sparse_batches/report.md"))
    args = parser.parse_args()
    if args.command == "report":
        report(args.root, args.out)
    elif not args.model:
        parser.error("--model is required")
    elif args.command == "calibrate":
        calibrate(args.root, args.model)
    else:
        heldout(args.root, args.model)
