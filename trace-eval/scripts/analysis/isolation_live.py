"""Measure batch failure isolation with and without replay-derived suspects, using real model calls.

Each process owns one endpoint and runs tests sequentially. Launch shards on separate GPUs to preserve serving
repeatability. The input recording selects batch/test pairs; fresh full-batch failures define the targets, and
the diagnosis never reads recorded mutant outcomes. Its results and every probe are written outside the history.

    python scripts/analysis/isolation_live.py --history runs/gemma8_batches --backend vllm \
        --url http://127.0.0.1:18100/v1 --shard 0 --shards 2 --out runs/isolation/gemma0.jsonl

By default: one revealing test per batch, plus every pair with no standalone culprit in the reference recording.
``--all`` selects all revealing pairs. Qwen can use the same pairs with its own baseline and cassette.
"""

import argparse
import json
import os
import tempfile
from pathlib import Path

from traceeval.catalog import load_catalog
from traceeval.experiment.culprits import member_replays, suspects
from traceeval.experiment.history import History
from traceeval.experiment.isolation import failure_signature, isolate_failure
from traceeval.experiment.live import CaseRunner, confirm_case
from traceeval.experiment.manifest import baseline_copy, drift
from traceeval.experiment.sutloader import load_sut
from traceeval.mutation import materialize_variant
from traceeval.mutation.catalog import batch


def pairs(reference, all_pairs=False):
    """A fixed list, including every recorded interaction; no reference outcomes enter diagnosis."""
    selected = set()
    for variant, meta in reference.mutation_meta.items():
        members = meta.get("members")
        if not members:
            continue
        revealing = sorted(reference.revealing_tests(variant))
        if revealing:
            selected.add((variant, revealing[0]))
        for test in revealing:
            if all_pairs or not any(test in reference.revealing_tests(m) for m in members):
                selected.add((variant, test))
    return sorted(selected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", type=Path, required=True)
    parser.add_argument("--reference", type=Path, default=Path("runs/gemma8_batches"))
    parser.add_argument("--backend", choices=["vllm", "llm", "replay"], required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--shards", type=int, default=1)
    parser.add_argument("--budget", type=float, default=0.05)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not 0 <= args.shard < args.shards:
        parser.error("shard must be between 0 and shards - 1")
    if drift(args.history):
        parser.error(f"history differs from the current application or catalog: {drift(args.history)}")
    # No broad cache may answer live probes or record changed-copy answers as a future baseline.
    os.environ.pop("TRACEEVAL_CACHE", None)
    os.environ["TRACEEVAL_VLLM_URL" if args.backend == "vllm" else "TRACEEVAL_LLM_BASE_URL"] = args.url
    os.environ["TRACEEVAL_JUDGE"] = "qwen" if args.backend == "llm" else "gemma"
    history, reference = History.load(args.history), History.load(args.reference)
    catalog = {c.id: c for c in load_catalog()}
    selected = pairs(reference, args.all)[args.shard :: args.shards]
    done = set()
    if args.out.exists():
        done = {(r["batch"], r["test"]) for r in map(json.loads, args.out.read_text().splitlines())}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    runner = CaseRunner(args.history, args.backend)
    with args.out.open("a", encoding="utf-8") as output:
        for index, (variant, test) in enumerate(selected, 1):
            if (variant, test) in done:
                continue
            row = {
                "batch": variant,
                "test": test,
                "backend": args.backend,
                "url": args.url,
                "history": str(args.history),
                "budget_fraction": args.budget,
                "signature_rule": "classification and complete set of failed assertion names",
            }
            members = reference.mutation_meta[variant]["members"]
            row["members"] = members
            if history.baseline_pass_rate(test) < 0.5:
                row["status"] = "baseline_fails"
            else:
                before = len(runner.events)
                with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
                    path, _ = materialize_variant(
                        batch(variant, "Diagnosis validation", members),
                        Path(temp),
                        baseline=baseline_copy(args.history),
                    )
                    sut = load_sut(path)
                    try:
                        failure = confirm_case(
                            lambda again, sut=sut, test=test, variant=variant: runner.once(
                                sut, catalog[test], variant, again
                            ),
                            lambda rec: not rec["passed"],
                            True,
                            True,
                        )
                    finally:
                        sut.unload()
                    row["detection"] = runner.events[before:]
                    if failure.matched:
                        target = failure_signature(
                            next(o.record for o in failure.observations if not o.record["passed"])
                        )
                        rows = member_replays(
                            members,
                            [catalog[test]],
                            args.history,
                            args.backend,
                            Path(temp) / "members",
                            baseline_copy(args.history),
                        )
                        named = suspects(rows, test)
                        row["suspects"] = named
                        for label, priority in (("suspects_first", named), ("all_members", [])):
                            result = isolate_failure(
                                members,
                                priority,
                                catalog[test],
                                target,
                                args.history,
                                args.backend,
                                args.budget * history.total_cost(),
                                batch_id=variant,
                                confirm=True,
                            )
                            row[label] = result.to_dict()
                        row["status"] = "diagnosed"
                    else:
                        row["status"] = failure.reason or "batch_passes"
            output.write(json.dumps(row) + "\n")
            output.flush()
            summary = row.get("suspects_first", {})
            print(
                f"{index}/{len(selected)} {variant} {test}: {row['status']} {summary.get('status', '')} "
                f"{summary.get('members', [])}",
                flush=True,
            )


if __name__ == "__main__":
    main()
