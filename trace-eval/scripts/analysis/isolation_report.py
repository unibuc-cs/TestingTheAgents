"""Audit the saved diagnosis evidence and summarize the four GPU shards; no model calls.

    python scripts/analysis/isolation_report.py runs/isolation/gemma0.jsonl runs/isolation/gemma1.jsonl \
        runs/isolation/qwen0.jsonl runs/isolation/qwen1.jsonl --out docs/results/gemma8_batches/isolation_live.md
"""

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import mean

from traceeval.experiment.isolation import failure_signature


def audit(result):
    """A completed diagnosis must include its reproducer, baseline and every one-member deletion."""
    probes = {tuple(p["members"]): p for p in result["probes"]}
    assert len(probes) == len(result["probes"]), "a subset was counted twice"
    assert sum(p["tokens"] for p in probes.values()) == result["tokens"]
    for p in probes.values():
        assert sum(e["tokens"] for e in p["events"]) == p["tokens"]
        if p["reproduced"] is not None:
            assert not any(e["limit"] for e in p["events"])
            valid = [e for e in p["events"] if e["classification"] != "INFRA_INVALID"]
            votes = [failure_signature(e) == result["target"] for e in valid]
            assert votes, "a decision has no valid observation"
            if valid[-1]["replayed"]:
                assert votes[-1] is p["reproduced"]
            else:
                assert votes.count(p["reproduced"]) >= 2, "a live decision was not confirmed"
    if result["status"] in ("culprit", "combination"):
        members = tuple(result["members"])
        assert result["minimal"] and probes[members]["reproduced"] is True
        assert probes[()]["reproduced"] is False
        assert all(e["passed"] for e in probes[()]["events"] if e["classification"] != "INFRA_INVALID")
        assert (len(members) == 1) == (result["status"] == "culprit")
        for member in members:
            assert probes[tuple(m for m in members if m != member)]["reproduced"] is False


def report(rows):
    """Markdown with observed outcomes and costs, distinguishing historical cases from fresh reproductions."""
    for row in rows:
        for method in ("suspects_first", "all_members"):
            if method in row:
                audit(row[method])
    lines = [
        "# Batch failure isolation, checked live",
        "",
        "Recorded on 2026-11-30 with two Gemma 4 E4B servers and two Qwen3.8-27B-FP8 servers on four H100 GPUs "
        "across the shared server and the SLURM cluster. Each endpoint served one test at a time, with prefix "
        "caching off and seed 0. The cluster Gemma server used a 70% memory allocation; the other servers used 85%.",
        "",
        "The sample selects the first revealing test of each of the 20 revealed batches in `runs/gemma8_batches`, "
        "plus all five batch/test pairs with no standalone culprit in that recording: 23 distinct pairs per model. "
        "Gemma uses that recording's baseline and cassette; Qwen uses `runs/qwen8_exact`. "
        "These cases were selected using Gemma's historical outcomes, not Qwen's.",
        "",
        "Every batch failure is first checked again live. Diagnosis uses its current failure signature: "
        "the classification and complete set of failed assertion names. A different assertion failure does not "
        "count. The baseline, full batch and every retained subset are checked. Reproduction and non-reproduction "
        "use two agreeing runs out of at most three, except for fully replayed outcomes. "
        "The recorded outcomes select the sample only; they are never the diagnosis oracle.",
        "",
        "Each reproducing case is diagnosed twice: with the replay's suspects tried first, and with no shortlist. "
        "Both use the same reduction algorithm and a separate allowance of 5% of the full suite's tokens. "
        "The allowance is checked between model requests, so one in-flight request can exceed it. "
        "Reported diagnosis cost includes full-batch reconfirmation and all subset repetitions, but excludes the "
        "initial check that detects the failure. No history or baseline cassette is updated.",
        "",
        "| model | sampled pairs | failures detected now | batch passes now | baseline fails |",
        "|---|---:|---:|---:|---:|",
    ]
    for backend, name in (("vllm", "Gemma"), ("llm", "Qwen")):
        group = [r for r in rows if r["backend"] == backend]
        counts = Counter(r["status"] for r in group)
        lines.append(
            f"| {name} | {len(group)} | {counts['diagnosed']} | {counts['batch_passes']} | {counts['baseline_fails']} |"
        )
    lines += [
        "",
        "| model | search | standalone culprit | combination | unresolved | mean probes | mean live tokens |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for backend, name in (("vllm", "Gemma"), ("llm", "Qwen")):
        for method in ("suspects_first", "all_members"):
            results = [r[method] for r in rows if r["backend"] == backend and method in r]
            if not results:
                continue
            counts = Counter(r["status"] for r in results)
            lines.append(
                f"| {name} | {method} | {counts['culprit']} | {counts['combination']} | "
                f"{counts['unresolved']} | {mean(len(r['probes']) for r in results):.2f} | "
                f"{mean(r['tokens'] for r in results):,.0f} |"
            )
    lines.append("")
    for backend, name in (("vllm", "Gemma"), ("llm", "Qwen")):
        paired = [
            r
            for r in rows
            if r["backend"] == backend
            and all(
                r.get(method, {}).get("status") in ("culprit", "combination")
                for method in ("suspects_first", "all_members")
            )
        ]
        if paired:
            prioritized = sum(r["suspects_first"]["tokens"] for r in paired)
            plain = sum(r["all_members"]["tokens"] for r in paired)
            if plain:
                lines.append(
                    f"- {name}: on {len(paired)} pairs completed by both searches, trying suspects first "
                    f"used {prioritized:,.0f} tokens against {plain:,.0f}, "
                    f"a reduction of {1 - prioritized / plain:.1%}."
                )
    lines += [
        "",
        "The saved evidence was audited: every completed result has a reproducing subset and a valid "
        "non-reproduction for every one-member deletion, including the empty baseline. This establishes "
        "minimality with respect to individual removals under the observed oracle, not the globally smallest "
        "subset or every cause. A combination reproduces the complete failure signature; it need not mean "
        "that each member passes all assertions on its own.",
        "",
        "Historical interaction labels need not persist under today's serving setup. Cases that now pass "
        "are reported as such. These measurements concern this selected testbed sample and do not establish "
        "production diagnosis accuracy.",
        "",
        "| model | batch | test | with suspects | members retained | tokens | without shortlist | tokens |",
        "|---|---|---|---|---|---:|---|---:|",
    ]
    for row in rows:
        a, b = row.get("suspects_first", {}), row.get("all_members", {})
        status = a.get("status", row["status"])
        if a.get("reason"):
            status += ": " + a["reason"]
        name = "Gemma" if row["backend"] == "vllm" else "Qwen"
        lines.append(
            f"| {name} | `{row['batch']}` | {row['test']} | {status} | "
            f"{', '.join(a.get('members', []))} | {a.get('tokens', 0):,.0f} | "
            f"{b.get('status', '')} | {b.get('tokens', 0):,.0f} |"
        )
    lines += [
        "",
        "Reproduction: run `scripts/analysis/isolation_live.py` once per endpoint with `--shards 2`, "
        "`--shard 0` on the shared server and `--shard 1` on the cluster for each model. "
        "Pass the four output files to `scripts/analysis/isolation_report.py`. "
        "The adjacent `isolation_evidence.json` retains the complete observations used by these tables.",
    ]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    rows = [json.loads(line) for path in args.inputs for line in path.read_text(encoding="utf-8").splitlines()]
    keys = [(r["backend"], r["batch"], r["test"]) for r in rows]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate batch/test pairs for a model")
    rows.sort(key=lambda r: (r["backend"], r["batch"], r["test"]))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(report(rows), encoding="utf-8")
    # Endpoint addresses are incidental to the results, so leave them out of the checked-in evidence.
    evidence = [{k: v for k, v in row.items() if k != "url"} for row in rows]
    args.out.with_name("isolation_evidence.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(f"audited {len(rows)} pairs; wrote {args.out}")


if __name__ == "__main__":
    main()
