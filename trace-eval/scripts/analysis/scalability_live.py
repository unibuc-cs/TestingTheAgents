"""Record frozen changes and fresh replay audits with checkpointed, sequential workers.

prepare replays the frozen sources without a model. record assigns whole test cases to disjoint shards,
records twice (adding a third run when outcomes differ), and checkpoints each case with a request-cost journal.
Only baseline answers are reused; live audit answers never enter any cassette.
An optional frozen schedule redistributes only unrecorded cases after a committed checkpoint.
GPT-OSS's stopping study permits concurrent workers only after its separate serving audit agrees.
"""

import argparse
import hashlib
import os
import random
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from traceeval.catalog import load_catalog
from traceeval.experiment.generations import atomic_json, baseline_identity, read_json, store_lock
from traceeval.experiment.history import History
from traceeval.experiment.manifest import baseline_copy, catalog_digest, selection_digest, tree_digest
from traceeval.experiment.refresh import ProbeRunner, _attempt, _spend, _valid_attempt, outcome, serving_identity
from traceeval.experiment.replay_first import cassette_path, cassette_replay, recording_engine
from traceeval.experiment.sutloader import load_sut


def key(variant, test, phase):
    return hashlib.sha256(f"{phase}:{variant}:{test}".encode()).hexdigest()[:20]


def scheduled_jobs(jobs, plan_path, model, shard, shards, schedule_path=None):
    """Use the original shards, or a complete, disjoint assignment of the remaining jobs."""
    if shards < 1 or not 0 <= shard < shards:
        raise ValueError("invalid shard")
    if schedule_path is None:
        return jobs[shard::shards], f"worker{shard}", {}
    schedule = read_json(schedule_path)
    if schedule["model"] != model or schedule["plan"] != hashlib.sha256(plan_path.read_bytes()).hexdigest():
        raise ValueError("schedule belongs to another model or frozen plan")
    if schedule["round"] < 1 or len(schedule["workers"]) != shards:
        raise ValueError("invalid scheduling round or worker count")
    assigned = [tuple(job) for worker in schedule["workers"] for job in worker]
    completed = [tuple(job) for job in schedule["completed"]]
    if len(set(assigned + completed)) != len(assigned + completed) or set(assigned + completed) != set(jobs):
        raise ValueError("schedule must cover each job exactly once, including completed cases")
    selected = [tuple(job) for job in schedule["workers"][shard]]
    return (
        selected,
        f"worker-r{schedule['round']}-{shard}",
        {
            "schedule": str(schedule_path.resolve()),
            "schedule_sha256": hashlib.sha256(schedule_path.read_bytes()).hexdigest(),
            "jobs": schedule["workers"][shard],
        },
    )


def replay_frozen(job):
    root, parent, variant, engine = job
    source = root / "sources" / variant["id"] / "sut"
    if tree_digest(source) != variant["source"]:
        raise ValueError("batch source changed")
    sut = load_sut(source)
    try:
        return cassette_replay(sut, load_catalog(), parent, engine, variant["id"])
    finally:
        sut.unload()


def prepare(root, parent, model, workers=1):
    if model == "gptoss":
        from scripts.analysis.repeatability import configure

        configure("http://127.0.0.1:18102/v1")  # Request settings must match the cassette, even for CPU-only replay.
    plan = read_json(root / "plan.json")
    if tree_digest(baseline_copy(parent)) != plan["source"]:
        raise ValueError("parent source differs from the frozen batch sources")
    folder = root / model
    all_rows = []
    jobs = [(root, parent, variant, recording_engine(parent)) for variant in plan["cases"]]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for variant, rows in zip(plan["cases"], pool.map(replay_frozen, jobs), strict=True):
            atomic_json(folder / "replays" / f"{variant['id']}.json", rows)
            all_rows.extend(rows)
            print(f"{model} {variant['id']}: {sum(r['replayed'] for r in rows)}/{len(rows)} replay", flush=True)
    eligible = [(r["variant"], r["test_id"]) for r in all_rows if r["replayed"]]
    audit = random.Random(20261130).sample(eligible, min(20, len(eligible)))
    atomic_json(
        folder / "inputs.json",
        {
            "parent": str(parent.resolve()),
            "catalog": catalog_digest(),
            "source": plan["source"],
            "selection": plan["selection"],
            "audit": audit,
        },
    )


def record(args):
    root, folder = args.root, args.root / args.model
    max_pairs = getattr(args, "max_pairs", None)
    deferred = {tuple(pair) for pair in (getattr(args, "defer_incomplete_pair", None) or [])}
    attempt = _attempt if getattr(args, "no_infra_retry", False) else _valid_attempt
    plan, inputs = read_json(root / "plan.json"), read_json(folder / "inputs.json")
    if selection_digest() != plan["selection"] or catalog_digest() != inputs["catalog"]:
        raise ValueError("selection code or catalog changed after the plan was frozen")
    parent = Path(inputs["parent"])
    os.environ.pop("TRACEEVAL_CACHE", None)
    backend = "vllm" if args.model == "gemma" else "llm"
    os.environ["TRACEEVAL_VLLM_URL" if backend == "vllm" else "TRACEEVAL_LLM_BASE_URL"] = args.url
    os.environ["TRACEEVAL_JUDGE"] = "gemma" if backend == "vllm" else "qwen"
    study = {}
    if args.model == "gptoss":
        from scripts.analysis.gptoss_stopping import collection_inputs, frozen_calibration
        from scripts.analysis.repeatability import configure

        configure(args.url)
        _, binding, qualified = collection_inputs(root, parent, args.server_start, args.shard)
        study.update(qualified)
        identity = serving_identity(backend, plan["serving_id"])
        if identity != binding["serving"] or args.shards != plan["parallel_workers"] or not args.roles:
            raise ValueError("use the qualified serving configuration, worker count and explicit study roles")
        if args.roles not in (["learning", "calibration"], ["evaluation"]) or args.schedule:
            raise ValueError("collect the two predefined study stages with their frozen shards")
        if args.roles == ["evaluation"]:
            frozen_calibration(root)
            from traceeval.experiment.generations import file_digest

            study["calibration"] = file_digest(root / "calibration.json")
        elif (root / "calibration.json").exists():
            raise ValueError("learning and calibration collection is sealed")
        study.update(server_start=args.server_start, roles=args.roles)
    else:
        identity = serving_identity(backend, "scalability-v1-prefix-off-serial-seed0")
    if any(not server["models"] for server in identity["servers"]):
        raise ValueError("endpoint is not ready")
    jobs = []
    selected_ids = {variant["id"] for variant in plan["cases"] if not args.roles or variant.get("role") in args.roles}
    for variant in plan["cases"]:
        if variant["id"] not in selected_ids:
            continue
        rows = read_json(folder / "replays" / f"{variant['id']}.json")
        jobs.extend((variant["id"], r["test_id"], "record") for r in rows if not r["replayed"])
    jobs.extend((variant, test, "audit") for variant, test in inputs["audit"] if variant in selected_ids)
    jobs, worker_name, scheduled = scheduled_jobs(
        jobs, root / "plan.json", args.model, args.shard, args.shards, args.schedule
    )
    if args.roles:
        worker_name += "-" + "-".join(args.roles)
    worker = folder / worker_name
    cases = {c.id: c for c in load_catalog()}
    allowance = 3 * History.load(parent).total_cost() * len(plan["cases"]) / args.shards
    with store_lock(worker):
        meta = {
            "serving": identity,
            "inputs": inputs,
            "parent_identity": baseline_identity(parent),
            "shard": args.shard,
            "shards": args.shards,
            **study,
            **scheduled,
        }
        meta_path = worker / "meta.json"
        if meta_path.exists() and read_json(meta_path) != meta:
            raise ValueError("worker resumption inputs or serving identity changed")
        atomic_json(meta_path, meta)
        sut, loaded, runner, transport, live_client = None, None, None, None, None
        try:
            if args.model == "gptoss":
                from openai import OpenAI

                transport = OpenAI(
                    base_url=args.url,
                    api_key=os.environ.get("TRACEEVAL_LLM_API_KEY", "EMPTY"),
                    max_retries=0,
                    timeout=600,
                )
                live_client = SimpleNamespace(model_id=identity["model"], chat=transport.chat)
            completed_this_run = 0
            for index, (variant, test, phase) in enumerate(jobs):
                path = worker / "cases" / f"{key(variant, test, phase)}.json"
                part = (
                    read_json(path)
                    if path.exists()
                    else {"variant": variant, "test": test, "phase": phase, "observations": [], "complete": False}
                )
                if part["complete"]:
                    continue
                if phase == "record" and (variant, test) in deferred:
                    if not path.is_file():
                        raise ValueError("deferral requires an existing incomplete checkpoint")
                    print(f"Deferred incomplete pair {variant}/{test} on shard {args.shard}", flush=True)
                    continue
                if loaded != variant:
                    if sut is not None:
                        sut.unload()
                    source = root / "sources" / variant / "sut"
                    expected = next(row["source"] for row in plan["cases"] if row["id"] == variant)
                    if tree_digest(source) != expected:
                        raise ValueError("batch source changed")
                    sut, loaded = load_sut(source), variant
                    runner = ProbeRunner(sut, backend)
                    if live_client is not None:
                        runner._client = live_client
                while len(part["observations"]) < 3:
                    observations = part["observations"]
                    if len(observations) >= 2:
                        signatures = [outcome(o["record"]) for o in observations]
                        if phase == "audit" or signatures[0] == signatures[1]:
                            break
                    observation = attempt(
                        worker,
                        runner,
                        cases[test],
                        cassette_path(parent),
                        phase,
                        allowance,
                        fresh=phase == "audit",
                        rep=len(observations),
                    )
                    # The cost journal retains paid retries; only valid outcomes determine the majority.
                    if observation["reason"]:
                        atomic_json(path, part)
                        raise RuntimeError(f"{variant}/{test}: {observation['reason']}")
                    observation["record"]["variant"] = variant
                    observation["record"]["uncached_tokens"] = observation["record"]["live_tokens"]
                    part["observations"].append(observation)
                    atomic_json(path, part)
                part["complete"] = True
                atomic_json(path, part)
                print(
                    f"{args.model}/{args.shard} {index + 1}/{len(jobs)} {phase} {variant} {test}: "
                    f"{len(part['observations'])} runs, {_spend(worker):,.0f} tokens",
                    flush=True,
                )
                completed_this_run += 1
                if completed_this_run == max_pairs:
                    break
        finally:
            if sut is not None:
                sut.unload()
            if transport is not None:
                transport.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare", "record"])
    parser.add_argument("--root", type=Path, default=Path("runs/scalability"))
    parser.add_argument("--model", choices=["gemma", "qwen", "gptoss"], required=True)
    parser.add_argument("--parent", type=Path)
    parser.add_argument("--url")
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--shards", type=int, default=2)
    parser.add_argument("--schedule", type=Path, help="frozen remaining-job assignments after a checkpoint")
    parser.add_argument("--server-start", help="audited server-start identity for the GPT-OSS stopping study")
    parser.add_argument("--roles", nargs="+", choices=["learning", "calibration", "evaluation"])
    parser.add_argument("--workers", type=int, default=1, help="CPU processes for prepare")
    parser.add_argument("--max-pairs", type=int, help="end this recording invocation after N new pair checkpoints")
    parser.add_argument(
        "--no-infra-retry", action="store_true", help="stop on the first invalid attempt during an isolated retry"
    )
    parser.add_argument(
        "--defer-incomplete-pair",
        nargs=2,
        action="append",
        metavar=("CHANGE", "TEST"),
        help="leave a previously interrupted pair incomplete while recording the rest of the shard",
    )
    args = parser.parse_args()
    if args.max_pairs is not None and (args.command != "record" or args.max_pairs < 1):
        parser.error("--max-pairs requires record and a positive number")
    if args.roles and args.model != "gptoss":
        parser.error("--roles is reserved for the GPT-OSS stopping study")
    if args.command == "prepare":
        if args.workers < 1:
            parser.error("--workers must be positive")
        prepare(args.root, args.parent or Path(f"runs/{args.model}8_exact"), args.model, args.workers)
    else:
        if not args.url or not 0 <= args.shard < args.shards:
            parser.error("record requires --url and a valid shard")
        record(args)


if __name__ == "__main__":
    main()
