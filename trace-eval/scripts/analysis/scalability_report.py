"""Validate frozen-change recordings and publish scalability comparisons without raw model answers."""

import argparse
import statistics
from collections import Counter
from pathlib import Path

from scripts.analysis.scalability_live import scheduled_jobs
from traceeval.experiment.generations import atomic_json, baseline_identity, file_digest, read_json
from traceeval.experiment.history import History
from traceeval.experiment.manifest import catalog_digest, selection_digest, tree_digest
from traceeval.experiment.refresh import outcome


def aggregates(rows):
    result = []
    for budget in sorted({r["budget"] for r in rows}):
        for strategy in sorted({r["strategy"] for r in rows}):
            selected = [r for r in rows if r["budget"] == budget and r["strategy"] == strategy]
            result.append(
                {
                    "budget": budget,
                    "strategy": strategy,
                    "changes": len(selected),
                    "regressions": sum(r["is_regression"] for r in selected),
                    "detected": sum(r["detected"] and r["is_regression"] for r in selected),
                    "false_alarms": sum(r["detected"] and not r["is_regression"] for r in selected),
                    "false_clean": sum(
                        r["is_regression"] and not r["detected"] and r["reason"] == "clean" for r in selected
                    ),
                    "mean_cost_fraction": statistics.mean(r["cost_fraction"] for r in selected),
                    "mean_tests": statistics.mean(len(r["tests"]) for r in selected),
                    "reasons": dict(Counter(r["reason"] for r in selected)),
                }
            )
    return result


def recording(root, model, plan, roles=None, *, unavailable=None, terminal_attempts=None):
    folder = root / model
    inputs = read_json(folder / "inputs.json")
    assert inputs["catalog"] == catalog_digest() and inputs["selection"] == plan["selection"]
    assert inputs["source"] == plan["source"]
    history = History.load(Path(inputs["parent"]))
    jobs, replay, observed = [], {}, {}
    selected_cases = [c for c in plan["cases"] if roles is None or c.get("role") in roles]
    selected_ids = {c["id"] for c in selected_cases}
    for case in selected_cases:
        variant = case["id"]
        rows = read_json(folder / "replays" / f"{variant}.json")
        assert {r["test_id"] for r in rows} == set(history.test_ids()) and len(rows) == len(history.test_ids())
        for row in rows:
            replay[variant, row["test_id"]] = row
            if not row["replayed"]:
                jobs.append((variant, row["test_id"], "record"))
    jobs.extend((variant, test, "audit") for variant, test in inputs["audit"] if variant in selected_ids)
    expected = set(jobs)
    unavailable, terminal_attempts = unavailable or {}, terminal_attempts or {}
    missing, terminal_seen = set(), set()
    tokens_by_phase, metadata, serving = Counter(), [], None
    for worker in sorted(folder.glob("worker*")):
        meta = read_json(worker / "meta.json")
        if roles is not None and not set(meta.get("roles", [])) <= set(roles):
            continue
        assert meta["inputs"] == inputs and meta["parent_identity"] == baseline_identity(inputs["parent"])
        assert meta["parent_identity"]["app"] == plan["source"]
        if serving is not None:
            assert meta["serving"] == serving, "model endpoints have different serving identities"
        serving = meta["serving"]
        worker_jobs = jobs
        if meta.get("roles"):
            worker_ids = {c["id"] for c in selected_cases if c.get("role") in meta["roles"]}
            worker_jobs = [job for job in jobs if job[0] in worker_ids]
        assigned, worker_name, scheduled = scheduled_jobs(
            worker_jobs,
            root / "plan.json",
            model,
            meta["shard"],
            meta["shards"],
            Path(meta["schedule"]) if "schedule" in meta else None,
        )
        if meta.get("roles"):
            worker_name += "-" + "-".join(meta["roles"])
        assert worker.name == worker_name and all(meta[k] == value for k, value in scheduled.items())
        assigned = set(assigned)
        metadata.append({"worker": worker.name, **{k: meta[k] for k in ("shard", "shards", "parent_identity")}})
        metadata[-1].update(
            {k: meta[k] for k in ("server_start", "endpoint", "qualification", "qualification_sha256") if k in meta}
        )
        if scheduled:
            metadata[-1]["schedule_sha256"] = scheduled["schedule_sha256"]
        for path in (worker / "cases").glob("*.json"):
            part = read_json(path)
            key = part["variant"], part["test"], part["phase"]
            assert key in assigned, f"case belongs to another worker: {path}"
            assert key not in observed and key not in missing, f"duplicated case: {path}"
            if not part["complete"]:
                if (
                    key[2] != "record"
                    or part["observations"]
                    or history.baseline_pass_rate(key[1]) >= 0.5
                    or (key[:2] not in unavailable or file_digest(path) != unavailable[key[:2]])
                ):
                    raise ValueError(f"incomplete case without an approved baseline-failure receipt: {path}")
                missing.add(key)
                continue
            assert 2 <= len(part["observations"]) <= 3
            assert all(not o["reason"] and not o["pending_request"] for o in part["observations"])
            # Keep only what the summary reads. Raw answers and line coverage stay in the checkpoints.
            for obs in part["observations"]:
                obs.pop("answers", None)
                rec = obs["record"]
                obs["record"] = {
                    field: rec[field]
                    for field in ("passed", "classification", "failed_checks", "live_tokens", "source", "rep")
                    if field in rec
                }
            observed[key] = part
        for path in (worker / "attempts").glob("*.json"):
            event = read_json(path)
            journal = path.relative_to(root).as_posix()
            if journal in terminal_attempts:
                if event["state"] != "infrastructure" or file_digest(path) != terminal_attempts[journal]:
                    raise ValueError(f"terminal error receipt changed: {path}")
                terminal_seen.add(journal)
            else:
                assert not event.get("pending_request") and event["state"] != "in_flight", "unknown request cost"
            tokens_by_phase[event["phase"]] += event["tokens"]
    assert metadata
    if {k[:2] for k in missing} != set(unavailable) or terminal_seen != set(terminal_attempts):
        raise ValueError("the observed gaps and terminal attempts differ from the approved receipts")
    assert set(observed) | missing == expected, f"missing or unexpected cases: {len(expected - set(observed))} missing"
    retained = sum(o["record"]["live_tokens"] for p in observed.values() for o in p["observations"])
    paid = sum(tokens_by_phase.values())
    assert paid >= retained
    counts, audits, disagreement = Counter(), [], []
    for (variant, test, phase), part in sorted(observed.items()):
        signatures = [outcome(o["record"]) for o in part["observations"]]
        if phase == "record" and len(signatures) == 2:
            assert signatures[0] == signatures[1], "disagreement has no third observation"
        if phase == "record" and len(set(signatures)) > 1:
            disagreement.append([variant, test])
        if phase == "audit":
            assert len(part["observations"]) == 2 and replay[variant, test]["replayed"]
            for obs in part["observations"]:
                assert obs["record"]["source"] == "fresh"
                counts.update(obs["comparison"])
                audits.append(
                    {
                        "variant": variant,
                        "test": test,
                        "rep": obs["record"]["rep"],
                        "outcome_changed": outcome(obs["record"]) != outcome(replay[variant, test]),
                        "comparison": obs["comparison"],
                        "tokens": obs["record"]["live_tokens"],
                    }
                )
    cases = []
    for case in selected_cases:
        variant = case["id"]
        regressions, novel = [], []
        for test in history.test_ids():
            if history.baseline_pass_rate(test) < 0.5 or not history.passes_unchanged(test):
                continue
            row = replay[variant, test]
            runs = (
                [row] if row["replayed"] else [o["record"] for o in observed[variant, test, "record"]["observations"]]
            )
            passed = sum(r["passed"] for r in runs) >= len(runs) / 2
            if not passed:
                regressions.append(test)
                if all(history.variant_pass_rate(member, test) >= 0.5 for member in case["members"]):
                    novel.append(test)
        cases.append(
            {
                "variant": variant,
                "components": case["components"],
                "changelists": len(case["members"]),
                "replayed": sum(r["replayed"] for (v, _), r in replay.items() if v == variant),
                "revealing_tests": regressions,
                "new_failures_relative_to_members": novel,
            }
        )
    eligibility = {}
    if unavailable:
        for role in sorted({c["role"] for c in selected_cases}):
            ids = {c["id"] for c in selected_cases if c["role"] == role}
            selectable = {
                k for k in expected if k[0] in ids and k[2] == "record" and history.baseline_pass_rate(k[1]) >= 0.5
            }
            fresh = {k for k in expected if k[0] in ids and k[2] == "audit"}
            eligibility[role] = {
                "eligible_planned": len(selectable),
                "eligible_complete": len(selectable & observed.keys()),
                "audits_planned": len(fresh),
                "audits_complete": len(fresh & observed.keys()),
            }
    return {
        "model": model,
        "serving": serving,
        "earlier_variants": sorted(history.variants),
        "workers": metadata,
        "cases": cases,
        "paid_tokens": paid,
        "tokens_by_phase": {p: tokens_by_phase[p] for p in ("record", "audit")},
        "retained_tokens": retained,
        "retry_or_recovery_tokens": paid - retained,
        "unknown_cost_attempts": 0,
        **({"unavailable_reached_pairs": [list(k[:2]) for k in sorted(missing)]} if missing else {}),
        **({"eligibility_by_role": eligibility} if eligibility else {}),
        "record_pairs": sum(p[2] == "record" for p in observed),
        "record_observations": sum(len(v["observations"]) for k, v in observed.items() if k[2] == "record"),
        "outcome_disagreements": disagreement,
        "audit_answers": dict(counts),
        "audits": audits,
    }


def report(root, out):
    plan = read_json(root / "plan.json")
    assert selection_digest() == plan["selection"], "selection changed after freezing"
    for case in plan["cases"]:
        assert tree_digest(root / "sources" / case["id"] / "sut") == case["source"]
    profile = read_json(root / "profile.json")
    assert profile["selection"] == plan["selection"]
    hardware = read_json(root / "hardware.json")
    assert len({d["uuid"] for d in hardware["devices"]}) == 4
    check_path = root / "gemma_client_reuse.json"
    client_check = read_json(check_path) if check_path.exists() else None
    reuse_note = ""
    if client_check:
        assert client_check["client_reused"] and len(client_check["observations"]) == 2
        assert all(
            r["tokens"] > 0
            and r["comparison"]["known"] == r["comparison"]["requests"]
            and not r["comparison"]["differ"]
            for r in client_check["observations"]
        )
        reuse_note = (
            "A separate check of the uncached-client reuse optimization made two fresh Gemma runs of "
            f"{client_check['test']}, costing {client_check['paid_tokens']:,.0f} additional tokens. "
            "Both retained exact known answers while using the same bare client. Each observation had separate "
            "token accounting; no audit answer was reused. Client construction measured about 2.9 seconds after "
            "startup on this host, which reuse avoids between observations. This is not a GPU throughput benchmark."
        )
    models = []
    for model in ("gemma", "qwen"):
        rec = recording(root, model, plan)
        heldout = read_json(root / f"{model}_heldout.json")
        live = read_json(root / f"{model}_live_evaluation.json")
        assert heldout["selection"] == live["selection"] == plan["selection"]
        assert not set(heldout["learn"]) & set(heldout["calibration"] + heldout["heldout"])
        assert not set(heldout["calibration"]) & set(heldout["heldout"])
        assert len(live["rows"]) == len(plan["cases"]) * 3 * 6
        for row in live["rows"]:
            case = next(c for c in rec["cases"] if c["variant"] == row["variant"])
            assert row["is_regression"] == bool(case["revealing_tests"])
            assert row["threshold"] is None
            members = next(c["members"] for c in plan["cases"] if c["id"] == row["variant"])
            assert not set(row["learn"]) & set(members + [row["variant"]])
            assert set(row["learn"]) <= set(rec["earlier_variants"])
        models.append(
            {
                "recording": rec,
                "heldout": aggregates(heldout["rows"]),
                "live": aggregates(live["rows"]),
                "split": {k: len(heldout[k]) for k in ("learn", "calibration", "heldout")},
                "oracle": heldout["oracle"],
                "calibration": heldout["values"],
                "live_rows": live["rows"],
            }
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(
        out.with_name("evidence.json"),
        {
            "selection": plan["selection"],
            "cases": plan["cases"],
            "profile": profile,
            "hardware": hardware,
            "client_reuse_check": client_check,
            "models": models,
        },
    )
    text = [
        "# Adaptive ordering beyond eight components",
        "",
        "The exact eight-component reference, the all-component factorized selector and the changelist-grouped "
        "comparison share replay, coverage and first-failure execution. The original method remains the default.",
        "",
        "## Protocol",
        "",
        "Seven batches were frozen before their new outcomes were recorded: two seeded, disjoint-file catalog "
        "batches at each target size (8, 16, 32 semantic components), plus one intended-benign control. Actual "
        "sizes are 8–33 components. Each reached case has two valid observations, with a third when outcomes "
        "disagree. Four H100 endpoints serve one case at a time, two per model, with prefix caching disabled. "
        "This is a common GPU-recorded outcome pool, evaluated offline for each strategy; the strategies were "
        "not each rerun independently on the GPUs.",
        "These recordings preceded the runner's uncached-client reuse optimization. Repeated local tokenizer "
        "initialization can leave gaps between Gemma requests; these timings are not used for a GPU throughput claim.",
        "",
        "Larger-batch training uses only earlier single changes, excluding batch members. Early clean stopping "
        "is disabled; a 10% miss-rate threshold fitted on small changes is not transferred. Failures incur "
        "confirmation cost: a first failure is rerun, with a third result breaking a pass/fail tie. A first pass "
        "uses one observation. Every replayed test costs zero in the strategy comparison.",
        "",
        "The separate small-change study uses 178 learning, 171 calibration and 342 held-out changes per model. "
        "Each ranking gets its own threshold at a 10% target, with the coverage floor enabled. These historical "
        "recordings provide majority outcomes and mean uncached costs; they do not supply confirmation for "
        "every case, so this study does not assume it. Thresholds require exchangeability within change groups.",
        "",
        "## Capacity",
        "",
        profile["measurement"] + ". End-to-end model construction and GPU serving are not timed.",
        "CPU environment: "
        + profile["environment"].get("cpu_name", profile["environment"]["processor"])
        + "; Python "
        + profile["environment"]["python"]
        + "; NumPy "
        + profile["environment"]["numpy"]
        + "; "
        + profile["environment"]["os"]
        + ".",
        "",
        "| Components | Method | Latent variables | Score (ms) | Peak traced MiB |",
        "|---|---|---|---|---|",
    ]
    for row in profile["rows"]:
        if row["components"] in (8, 16, 32, 256):
            text.append(
                f"| {row['components']} | {row['method']} | {row['latent_variables']} | "
                f"{row['decision_ms']:.2f} | {row['peak_mib']:.2f} |"
            )
    text += [
        "",
        "Allocation includes synthetic model assembly and one score; score time excludes assembly. "
        "The capped exact method's flat resource use comes from discarding components above eight. "
        "The full exact reference is measured only through 16 components.",
        "",
        "## Detection and token cost",
        "",
        "Cost is the mean over all evaluated changes, as a percentage of one baseline suite. "
        "Budgets and charged outcomes are identical for the three methods within each study. A nominal budget "
        "gates the estimated next-test cost; that test's actual cost and failure confirmation can overrun it.",
        "",
        "| Study | Model | Budget | Method | Detected / regressions | False clean | Mean tokens (% suite) |",
        "|---|---|---|---|---|---|---|",
    ]
    for model in models:
        for study in ("heldout", "live"):
            for row in model[study]:
                if row["budget"] in (0.02, 0.05, 1.0):
                    text.append(
                        f"| {study} | {model['recording']['model']} | {row['budget']:.0%} | {row['strategy']} | "
                        f"{row['detected']} / {row['regressions']} | {row['false_clean']} | "
                        f"{100 * row['mean_cost_fraction']:.2f} |"
                    )
    text += [
        "",
        "## Recording and repeatability audit",
        "",
        "Paid recording tokens cover collection of the common outcome pool, including repetitions, retries and "
        "audits. They are separate from the per-strategy costs above. The audit samples 20 replayed batch/test "
        "pairs per model, twice each, with fresh model calls whose answers never enter the cassette.",
        "",
        "| Model | Reached pairs / valid runs | Paid tokens | "
        "Audit requests / known / different | Changed audit outcomes |",
        "|---|---|---|---|---|",
    ]
    for model in models:
        rec, counts = model["recording"], model["recording"]["audit_answers"]
        text.append(
            f"| {rec['model']} | {rec['record_pairs']} / {rec['record_observations']} | {rec['paid_tokens']:,.0f} | "
            f"{counts.get('requests', 0)} / {counts.get('known', 0)} / {counts.get('differ', 0)} | "
            f"{sum(a['outcome_changed'] for a in rec['audits'])} / {len(rec['audits'])} |"
        )
    text += [
        "",
        "| Model | Batch | Changelists | Components | Replayed tests | "
        "Revealing tests | New failures relative to members |",
        "|---|---|---|---|---|---|---|",
    ]
    for model in models:
        for row in model["recording"]["cases"]:
            text.append(
                f"| {model['recording']['model']} | {row['variant']} | {row['changelists']} | {row['components']} | "
                f"{row['replayed']} | {len(row['revealing_tests'])} | {len(row['new_failures_relative_to_members'])} |"
            )
    non_regressing = sum(not c["revealing_tests"] for m in models for c in m["recording"]["cases"])
    controls = "; ".join(
        f"{m['recording']['model']}: revealing tests = {len(c['revealing_tests'])}"
        for m in models
        for c in m["recording"]["cases"]
        if c["variant"] == "scale_benign"
    )
    text += [
        "",
        f"The intended-benign control is labeled by its observed result ({controls}). "
        f"There are {non_regressing} non-regressing model/batch cases in this larger-batch sample. "
        + (
            "With no passing batch, this sample cannot assess false alarms or clean-change stopping costs."
            if not non_regressing
            else ""
        ),
        "",
        "A new batch failure relative to its members is an interaction candidate: the batch fails where every "
        "member's earlier majority outcome passed. Cross-recording model variation can also cause that pattern; "
        "this comparison alone does not establish a causal interaction.",
        "",
        reuse_note,
        "",
        "## Limits and reproduction",
        "",
        "The probability updates are exact within the independent noisy-OR model until the first failure; "
        "ranking approximates joint information gain. Neither factorization nor changelist grouping models "
        "arbitrary interactions. Controlled tests additionally cover a joint-only failure beyond the original cap. "
        "Seven batches in one application do not establish a production miss-rate bound or superiority of one "
        "ranking. Combining many mutants can make failures easier to expose than a day with one faulty changelist. "
        "The repeatability audit is a sample, not a proof for every reused answer. Hardware timing is "
        "not a comparison of model throughput. The saved live rows also retain model-assembly and selection-loop "
        "times; fitting on historical changes and model serving are excluded from those timings.",
        "",
        "The scripts are `scripts/analysis/scalability.py` (profile and freeze), `scalability_live.py` "
        "(replay and record), `scalability_evaluate.py` (held-out and larger-batch evaluation), and "
        "`scalability_report.py` (validate and publish). `evidence.json` retains source/selection fingerprints, "
        "members, calibrated values, every strategy trajectory and compact audit evidence. Raw observations "
        "and request-cost journals remain under `runs/scalability/`.",
        "",
    ]
    out.write_text("\n".join(text), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report(args.root, args.out)
