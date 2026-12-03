"""Finish a cold refresh using one sequential worker per GPU, preserving its checkpoints and paid-token ledger.

This measurement helper holds the store's writer lock while workers write separate journals. The coordinator
alone publishes case checkpoints and merges those journals. The normal refresh command subsequently verifies,
audits and promotes the candidate. Every endpoint must match the frozen serving metadata and declared identity.
"""

import argparse
import atexit
import json
import os
import sys
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from datetime import datetime, timezone
from pathlib import Path

from traceeval.catalog import load_catalog
from traceeval.experiment.generations import atomic_json, baseline_identity, read_json, store_lock
from traceeval.experiment.history import History
from traceeval.experiment.manifest import baseline_copy, catalog_digest, tree_digest
from traceeval.experiment.refresh import ProbeRunner, _case_key, _spend, _valid_attempt, refresh, serving_identity
from traceeval.experiment.replay_first import cassette_path
from traceeval.experiment.sutloader import load_sut


def endpoint(backend, url):
    os.environ.pop("TRACEEVAL_CACHE", None)
    os.environ["TRACEEVAL_VLLM_URL" if backend == "vllm" else "TRACEEVAL_LLM_BASE_URL"] = url
    os.environ["TRACEEVAL_JUDGE"] = "qwen" if backend == "llm" else "gemma"


def initialize(source, backend, url, config):
    global RUNNER
    sys.dont_write_bytecode = True
    endpoint(backend, url)
    if serving_identity(backend, config["serving"]["id"]) != config["serving"]:
        raise ValueError("worker endpoint differs from the frozen serving setup")
    sut = load_sut(source)
    atexit.register(sut.unload)
    RUNNER = ProbeRunner(sut, backend, config["max_calls"])


def record(case, part, journal, config, available):
    allowance = _spend(journal) + available
    while len(part["observations"]) < config["reps"]:
        result = _valid_attempt(
            journal,
            RUNNER,
            case,
            cassette_path(config["parent"]),
            "record",
            allowance,
            fresh=True,
            rep=len(part["observations"]),
        )
        if result["reason"]:
            return part, result["reason"]
        part["observations"].append(result)
    return part, None


def merge_journal(journal, generation):
    for path in (journal / "attempts").glob("*.json"):
        destination = generation / "attempts" / f"{journal.name}-{path.name}"
        if not destination.exists():
            atomic_json(destination, read_json(path))


def finish_measurement(folder, endpoints):
    """Record the scheduling handoff, including its idle gap, without changing any baseline observations."""
    store = folder / "store"
    generation = store / "generations/day2"
    with store_lock(store):
        config = read_json(generation / "refresh_config.json")
        result = read_json(generation / "refresh.json")
        manifest_path = generation / "history/manifest.json"
        manifest = read_json(manifest_path)
        handoff = json.loads((folder / "handoff.json").read_text(encoding="utf-8-sig"))
        completed = manifest.get("generation", {}).get("completed_at") or datetime.now(timezone.utc).isoformat()
        elapsed_after_handoff = (
            datetime.fromisoformat(completed) - datetime.fromisoformat(handoff["stopped_at"])
        ).total_seconds()
        execution = {
            "initial_workers": 1,
            "completion_workers": endpoints,
            "tests_per_endpoint": 1,
            "verification_workers": 1,
            "audit_workers": 1,
            "handoff": handoff,
            "completed_at": completed,
            "helper": "scripts/analysis/refresh_parallel.py",
        }
        atomic_json(generation / "execution.json", execution)
        manifest["baseline"].update(workers=endpoints, initial_workers=1, tests_per_endpoint=1)
        atomic_json(manifest_path, manifest)
        summary = {
            "backend": config["serving"]["backend"],
            "mode": "cold",
            "history": Path(config["parent"]).name,
            "parallel_endpoints": endpoints,
            "handoff": handoff,
            "days": {"day2": {"seconds": handoff["previous_seconds"] + elapsed_after_handoff, "report": result}},
        }
        atomic_json(folder / "measurement.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="the existing cold measurement folder")
    parser.add_argument("--urls", nargs="+", required=True)
    parser.add_argument("--budget", type=float, default=4)
    args = parser.parse_args()
    handoff = json.loads((args.folder / "handoff.json").read_text(encoding="utf-8-sig"))
    if handoff["pending_request"]:
        raise ValueError("this measurement requires a handoff between requests with fully known token cost")
    datetime.fromisoformat(handoff["stopped_at"])
    store = args.folder / "store"
    generation = store / "generations/day2"
    config = read_json(generation / "refresh_config.json")
    if not config["full"] or config["reuse"]:
        raise ValueError("this helper only completes cold measurement recordings")
    backend = config["serving"]["backend"]
    source = args.folder / "sources/benign_brand_skill_prose_reworded/sut"
    with store_lock(store):
        if tree_digest(source) != config["app"] or tree_digest(baseline_copy(generation)) != config["app"]:
            raise ValueError("source changed")
        if catalog_digest() != config["catalog"] or baseline_identity(config["parent"]) != config["parent_identity"]:
            raise ValueError("parent or catalog changed")
        pending = []
        for case in load_catalog():
            path = generation / "cases" / f"{_case_key(case.id)}.json"
            part = read_json(path) if path.exists() else {"test": case.id, "replayed": False, "observations": []}
            if len(part["observations"]) < config["reps"]:
                pending.append((case, part, path))
        allowance = args.budget * History.load(config["parent"]).total_cost()
        pools, futures = [], {}
        try:
            for i, url in enumerate(args.urls):
                journal = generation / "workers" / f"gpu{i}"
                merge_journal(journal, generation)
                pool = ProcessPoolExecutor(
                    max_workers=1,
                    initializer=initialize,
                    initargs=(baseline_copy(generation), backend, url, config),
                )
                pools.append((pool, journal))

            def submit(pool, journal):
                if not pending:
                    return
                case, part, path = pending.pop(0)
                # Reserve each dispatched worker's allowance until its journal is merged, so concurrent
                # workers cannot spend the same headroom. This experiment's budget exceeds the full cost.
                reserved = sum(entry[3] for entry in futures.values())
                remaining = max(0, allowance - _spend(generation) - reserved) / (len(pools) - len(futures))
                future = pool.submit(record, case, part, journal, config, remaining)
                futures[future] = (pool, journal, path, remaining)

            for pool, journal in pools:
                submit(pool, journal)
            while futures:
                completed, _ = wait(futures, return_when=FIRST_COMPLETED)
                for future in completed:
                    pool, journal, path, _ = futures.pop(future)
                    part, reason = future.result()
                    merge_journal(journal, generation)
                    atomic_json(path, part)
                    print(
                        f"parallel {part['test']}: {reason or 'recorded'}, {_spend(generation):,.0f} tokens", flush=True
                    )
                    if reason:
                        raise RuntimeError(f"recording unresolved: {reason}")
                    submit(pool, journal)
        finally:
            for pool, journal in pools:
                pool.shutdown(wait=True, cancel_futures=True)
                merge_journal(journal, generation)
    endpoint(backend, args.urls[0])
    result = refresh(
        source,
        config["parent"],
        store,
        "day2",
        backend=backend,
        serving_id=config["serving"]["id"],
        reps=config["reps"],
        audit_sample=config["audit_sample"],
        audit_reps=config["audit_reps"],
        seed=config["seed"],
        budget=args.budget,
        max_calls=config["max_calls"],
        resume=True,
        full=True,
    )
    finish_measurement(args.folder, len(args.urls))
    print(f"cold day2: {result['status']}; {result['live_tokens']:,.0f} live tokens", flush=True)


if __name__ == "__main__":
    main()
