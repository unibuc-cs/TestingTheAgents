"""Audit saved refresh measurements and publish their token costs, repeatability observations and provenance."""

import argparse
import math
from collections import Counter
from pathlib import Path

from traceeval.experiment.generations import atomic_json, baseline_identity, read_json, resolve_history
from traceeval.experiment.history import History
from traceeval.experiment.refresh import _case_key, outcome


def evidence(folder, day, measurement):
    generation = folder / "store/generations" / day
    config = read_json(generation / "refresh_config.json")
    report = read_json(generation / "refresh.json")
    assert report == measurement["report"], "measurement differs from the generation's final report"
    assert baseline_identity(config["parent"]) == config["parent_identity"], "parent was modified"
    events = [read_json(path) for path in (generation / "attempts").glob("*.json")]
    assert sum(event["tokens"] for event in events) == report["live_tokens"]
    assert sum(bool(event.get("pending_request")) for event in events) == report["unknown_cost_attempts"]
    parts = [read_json(path) for path in (generation / "cases").glob("*.json")]
    retained_record_tokens = sum(
        observation["record"]["live_tokens"] for part in parts for observation in part["observations"]
    )
    recording_recovery_tokens = report["tokens_by_phase"].get("record", 0) - retained_record_tokens
    assert recording_recovery_tokens >= 0 and report.get("imported_live_tokens", 0) == 0
    execution_path = generation / "execution.json"
    audits = []
    counts = Counter()
    changed = set()
    for path in sorted((generation / "audit").glob("*.json")):
        result = read_json(path)
        record = result["record"]
        test = record["test_id"]
        verified = read_json(generation / "verification" / f"{_case_key(test)}.json")["record"]
        same = outcome(record) == outcome(verified)
        if not same:
            changed.add(test)
        counts.update(result["comparison"])
        audits.append(
            {
                "test": test,
                "rep": record["rep"],
                "passed": record["passed"],
                "classification": record["classification"],
                "failed_checks": record["failed_checks"],
                "outcome_matches": same,
                "tokens": record["live_tokens"],
                "answers": result["comparison"],
            }
        )
    if "audit_answers" in report:
        assert dict(counts) == report["audit_answers"] and sorted(changed) == report["audit_outcome_changes"]
    if report["status"] == "complete":
        assert resolve_history(generation) == generation.resolve()
        history = History.load(generation)
        assert len(history.baseline) == report["cases"] == 180
        parent = History.load(config["parent"])
        assert not [
            test
            for test in history.baseline
            if history.baseline_pass_rate(test) < 0.5
            and (test not in parent.baseline or parent.baseline_pass_rate(test) >= 0.5)
        ], "a newly failing test was promoted"
        assert math.isclose(history.total_cost(), report["baseline_tokens"])
        assert sum(stats.n for stats in history.baseline.values()) == (
            report["replayed"] + config["reps"] * report["reached"]
        )
        assert len(audits) == len(report["audit_sample"]) * config["audit_reps"] == 40
        assert not changed and not counts["differ"] and counts["known"] == counts["requests"]
        assert not history.variants and report["unknown_cost_attempts"] == 0
        counts_per_test = Counter(stats.n for stats in history.baseline.values())
    else:
        counts_per_test = {}
    return {
        "model": "Qwen" if config["serving"]["backend"] == "llm" else "Gemma",
        "day": day,
        "seconds": measurement["seconds"],
        "report": report,
        "source": config["app"],
        "catalog": config["catalog"],
        "serving": config["serving"],
        "parent_identity": config["parent_identity"],
        "baseline_identity": baseline_identity(generation),
        "record_counts": dict(counts_per_test),
        "recording_recovery_tokens": recording_recovery_tokens,
        "reference_tokens": report["live_tokens"] - recording_recovery_tokens,
        "execution": read_json(execution_path) if execution_path.exists() else {"tests_per_endpoint": 1, "workers": 1},
        "audits": audits,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    rows = []
    for model in ("gemma", "qwen"):
        for mode in ("warm", "cold"):
            folder = args.root / f"{model}_{mode}"
            measurement = read_json(folder / "measurement.json")
            for day, result in measurement["days"].items():
                rows.append({"mode": mode, **evidence(folder, day, result)})
    by = {(row["model"], row["mode"], row["day"]): row for row in rows}
    comparisons = []
    for model in ("Gemma", "Qwen"):
        warm = by.get((model, "warm", "day2"))
        cold = by[(model, "cold", "day2")]
        if warm:
            assert warm["source"] == cold["source"] and warm["catalog"] == cold["catalog"]
            assert warm["serving"] == cold["serving"]
        if warm and warm["report"]["status"] == cold["report"]["status"] == "complete":
            first = by[(model, "warm", "day1")]
            assert warm["parent_identity"] == first["baseline_identity"]
            warm_generation = args.root / f"{model.lower()}_warm/store/generations/day2"
            cold_generation = args.root / f"{model.lower()}_cold/store/generations/day2"
            observed, different = 0, []
            for path in sorted((cold_generation / "cases").glob("*.json")):
                part = read_json(path)
                verified = read_json(warm_generation / "verification" / path.name)["record"]
                for observation in part["observations"]:
                    observed += 1
                    record = observation["record"]
                    if outcome(record) != outcome(verified):
                        different.append({"test": part["test"], "rep": record["rep"]})
            assert observed == 540
            comparisons.append(
                {
                    "model": model,
                    "day2_saving": 1 - warm["report"]["live_tokens"] / cold["reference_tokens"],
                    "day2_saving_against_actual_spend": 1
                    - warm["report"]["live_tokens"] / cold["report"]["live_tokens"],
                    "two_days_share_of_one_cold": (first["report"]["live_tokens"] + warm["report"]["live_tokens"])
                    / cold["reference_tokens"],
                    "cold_observations_compared_with_warm": observed,
                    "cold_outcome_differences": different,
                }
            )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(args.out.with_name("evidence.json"), {"runs": rows, "comparisons": comparisons})
    lines = [
        "# Rolling baseline refresh: live validation",
        "",
        "Measured 2026-11-30.",
        "",
        "Each model initially used two H100 endpoints: an incremental two-day sequence on fmi0 and a cold",
        "recording on HPC. After the incremental runs finished, the remaining cold cases were shared across",
        "both endpoints for each model. All four GPUs then worked on cold recordings, one test at a time per",
        "GPU; verification and audit remained sequential per model. vLLM 0.31.0, seed 0,",
        "32,768 context, prefix caching off, and the agents' model as judge. Gemma is google/gemma-4-E4B-it;",
        "Qwen is Qwen/Qwen3.8-27B-FP8. Parents: gemma8_exact and qwen8_exact.",
        "Gemma's GPU-memory fraction was 0.85 on fmi0 and 0.70 on HPC; Qwen used 0.85. Both sites disabled",
        "the FlashInfer sampler and DeepGEMM, with max-num-seqs 128. Qwen used qwen3_coder tool parsing and",
        "qwen3 reasoning parsing, with thinking and image/video inputs disabled. The serving identifier is an",
        "operator declaration, not cryptographic attestation of the weight files or the complete host environment.",
        "",
        "Day 1 changes a comment and docstring in the links service. Day 2 also rewords the brand skill's prose.",
        "Cold records that identical day-2 source from scratch. Each reached test has three valid repetitions;",
        "a completed replay needs one. The audit samples 20 tests with seed 0 and runs each fully live twice.",
        "Warm audits sample replayed tests; cold audits sample all tests. The policy matches, but the day-2",
        "sample populations can differ. No earlier check receipts are imported in this measurement.",
        "",
        "| Model | Run | Status | Replayed / 180 | Record tokens | Audit tokens | Total live tokens | Minutes |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        report = row["report"]
        phase = report["tokens_by_phase"]
        lines.append(
            f"| {row['model']} | {row['mode']} {row['day']} | {report['status']} | "
            f"{report.get('replayed', 'n/a')} | {phase.get('record', 0):,.0f} | {phase.get('audit', 0):,.0f} | "
            f"{report['live_tokens']:,.0f} | {row['seconds'] / 60:.1f} |"
        )
    lines += [
        "",
        "Costs include the fresh audit and any retries within each reported run. Replay and cassette",
        "verification use zero model tokens. Elapsed times include local traversal and checkpointing; GPU",
        "placement and contention are not controlled well enough for a hardware speedup claim. Cold times",
        "include the scheduling handoff and its idle gap. The handoff stopped between model requests,",
        "preserving all known costs and leaving no request with unknown cost.",
        "",
    ]
    for row in rows:
        if row["recording_recovery_tokens"]:
            lines.append(
                f"{row['model']} {row['mode']} {row['day']}: the total includes "
                f"{row['recording_recovery_tokens']:,.0f} recording tokens from interrupted or retried observations "
                "that did not enter the baseline. The comparison below removes that overhead from the cold "
                f"denominator, using {row['reference_tokens']:,.0f} tokens for the complete recording and audit."
            )
            lines.append("")
    for comparison in comparisons:
        lines.append(
            f"{comparison['model']}: day-2 incremental refresh uses {comparison['day2_saving']:.1%} fewer tokens "
            "than cold recording plus audit of the same source, excluding cold recording recovery overhead. "
            "The two-day incremental total, including both "
            f"audits, is {comparison['two_days_share_of_one_cold']:.1%} of that one cold recording."
        )
        lines.append("")
        lines.append(
            f"Against the day-2 incremental cassette's verified outcomes, "
            f"{len(comparison['cold_outcome_differences'])} of "
            f"{comparison['cold_observations_compared_with_warm']} fully fresh cold observations differ "
            "in pass/fail, classification or failed checks."
        )
        lines.append("")
    lines += [
        "| Model | Run | Fresh audit runs | Model requests | Answer differences | Changed outcomes |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for row in rows:
        report = row["report"]
        lines.append(
            f"| {row['model']} | {row['mode']} {row['day']} | {len(row['audits'])} | "
            f"{report.get('audit_answers', {}).get('requests', 0)} | "
            f"{report.get('audit_answers', {}).get('differ', 0)} | "
            f"{len(report.get('audit_outcome_changes', []))} |"
        )
    lines += [
        "",
        "The evidence file records the sample, every audit outcome and comparison count, source and parent",
        "fingerprints, serving metadata and cost breakdowns. The report generator verifies published seals,",
        "unchanged parents, journal totals and audit counts before producing these tables.",
        "",
        "This is one two-day sequence of two intended benign edits, not a distribution of production days.",
        "A passing sample does not prove repeatability for unsampled requests. The cold recording uses",
        "three repetitions on all tests; the warm recording replaces them with one deterministic replay",
        "where possible. It therefore depends on conditions R and D, which the audit only samples.",
        "",
        "An earlier pilot was stopped after a Windows file-sharing violation in checkpoint publication.",
        "It preserved the old baseline but exposed a misclassification of storage failure as an app failure.",
        "Atomic writes now retry transient locks, and persistent journal errors are explicitly unresolved.",
        "The tables use fresh runs after that fix and exclude pilot and server-startup costs. Unit tests",
        "also cover injected answer drift, new failures, budget resume and interrupted publication.",
        "",
        "Reproduce with `scripts/analysis/refresh_live.py` (warm and cold on dedicated endpoints), then",
        "`scripts/analysis/refresh_report.py <root> --out docs/results/refresh_live/report.md`.",
        "",
    ]
    args.out.write_text("\n".join(lines), encoding="utf-8")
    print(f"Audited {len(rows)} runs -> {args.out}")


if __name__ == "__main__":
    main()
