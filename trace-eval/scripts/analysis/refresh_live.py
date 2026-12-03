"""Compare a two-day incremental refresh with a cold recording of the same final app.

Run warm and cold in separate processes on dedicated endpoints, with one test in flight on each GPU. The warm
sequence changes a code comment/docstring on day 1 and the brand skill's prose on day 2. Cold records day 2 from
scratch. Both use three reached-test repetitions and the same seeded, fresh audit policy. No diagnostic outputs
are imported. Reports retain blocked or unresolved runs rather than silently promoting them.
"""

import argparse
import os
import time
from pathlib import Path

from traceeval.experiment.generations import atomic_json, read_json
from traceeval.experiment.refresh import refresh
from traceeval.mutation import get_mutation, materialize_variant


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", type=Path, required=True)
    parser.add_argument("--backend", choices=["vllm", "llm"], required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--mode", choices=["warm", "cold"], required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    os.environ.pop("TRACEEVAL_CACHE", None)
    os.environ["TRACEEVAL_VLLM_URL" if args.backend == "vllm" else "TRACEEVAL_LLM_BASE_URL"] = args.url
    os.environ["TRACEEVAL_JUDGE"] = "qwen" if args.backend == "llm" else "gemma"
    args.out.mkdir(parents=True, exist_ok=True)
    source_root = args.out / "sources"
    day1 = source_root / "benign_code_comment_docstring/sut"
    if not day1.exists():
        day1, _ = materialize_variant(get_mutation("benign_code_comment_docstring"), source_root)
    day2 = source_root / "benign_brand_skill_prose_reworded/sut"
    if not day2.exists():
        day2, _ = materialize_variant(get_mutation("benign_brand_skill_prose_reworded"), source_root, baseline=day1)
    store = args.out / "store"
    summary_path = args.out / "measurement.json"
    summary = (
        read_json(summary_path)
        if summary_path.exists()
        else {
            "backend": args.backend,
            "mode": args.mode,
            "history": str(args.history),
            "days": {},
            "serving": "vLLM 0.31.0; seed 0; sequential; prefix cache off; 32768 context; same-model judge",
        }
    )
    days = [("day1", day1), ("day2", day2)] if args.mode == "warm" else [("day2", day2)]
    for name, source in days:
        parent = store if args.mode == "warm" and name == "day2" else args.history
        before = time.perf_counter()
        result = refresh(
            source,
            parent,
            store,
            name,
            backend=args.backend,
            serving_id="vllm031-seed0-sequential-no-prefix-cache-ctx32768",
            reps=3,
            audit_sample=20,
            audit_reps=2,
            seed=0,
            budget=4,
            full=args.mode == "cold",
            resume=(store / "generations" / name).exists(),
        )
        elapsed = time.perf_counter() - before
        entry = summary["days"].get(name, {})
        summary["days"][name] = {"seconds": entry.get("seconds", 0) + elapsed, "report": result}
        atomic_json(summary_path, summary)
        print(
            f"{args.mode} {name}: {result['status']}; {result['live_tokens']:,.0f} live tokens; {elapsed:.1f}s",
            flush=True,
        )
        if result["status"] != "complete":
            break


if __name__ == "__main__":
    main()
