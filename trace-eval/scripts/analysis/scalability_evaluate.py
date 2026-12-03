"""Compare selectors and stopping policies on frozen single-change and batch recordings.

Generated changes use separate learning, calibration and evaluation splits. The original seven-batch
comparison disables early clean stopping; sparse_evaluate.py and gptoss_stopping.py fit separate thresholds.
Every strategy uses the same recorded observations and permitted earlier training changes.
"""

import argparse
import math
import random
import time
from dataclasses import replace
from pathlib import Path

from traceeval.catalog import load_catalog
from traceeval.experiment.coverage import enforce_floor_verdict
from traceeval.experiment.evaluate import _load
from traceeval.experiment.generations import atomic_json, file_digest, read_json
from traceeval.experiment.history import History
from traceeval.experiment.history import TestStats as RunStats
from traceeval.experiment.manifest import selection_digest
from traceeval.experiment.replay_first import Replays
from traceeval.experiment.stopping import calibration_split, group_of, stop_values, threshold
from traceeval.mutation.changeset import ChangeSet
from traceeval.mutation.generator import split
from traceeval.selection import SelectionContext, get_strategy

METHODS = ("adaptive_bayes", "adaptive_factorized", "adaptive_grouped")
BUDGETS = (0.02, 0.05, 0.1, 0.2, 0.5, 1.0)


def confirmed_oracle(history, variant, prefix, confirm=True):
    def oracle(test):
        runs = history.variants[variant][test].valid_runs

        def cost(rec):
            if rec.get("stand_in"):
                return 0.0
            if "live_tokens" in rec:
                return float(rec["live_tokens"])
            known = (rec.get("cassette") or {}).get("known_tokens", prefix.get(test, 0.0))
            return max(0.0, float(rec["tokens"]) - known)

        if not confirm:
            return sum(bool(r["passed"]) for r in runs) / len(runs) >= 0.5, sum(cost(r) for r in runs) / len(runs)
        first = runs[0]
        if first["passed"] or first.get("stand_in"):
            return bool(first["passed"]), cost(first)
        if len(runs) < 2:
            raise ValueError(f"failure has no confirmation: {variant}/{test}")
        if not runs[1]["passed"]:
            return False, cost(first) + cost(runs[1])
        if len(runs) < 3:
            raise ValueError(f"failure needs a third observation: {variant}/{test}")
        return bool(runs[2]["passed"]), sum(cost(r) for r in runs[:3])

    return oracle


def evaluate(
    history,
    replays,
    catalog,
    variants,
    train_of,
    values=None,
    groups=None,
    confirm=True,
    budgets=BUDGETS,
    methods=METHODS,
    eps_clean=-math.inf,
    unavailable=None,
):
    rows, fits = [], {}
    for v in variants:
        change = history.changesets[v]
        revealing = history.revealing_tests(v)
        found = [
            t for t in replays.replayed(v) if history.baseline_pass_rate(t) >= 0.5 and not replays.rows[v][t]["passed"]
        ]
        ctx = SelectionContext(
            change,
            catalog,
            history,
            history.total_cost(),
            random.Random(0),
            train_variants=train_of(v),
            replayed=replays.replayed(v),
            prefix=replays.prefix(v),
            missing=history.missing(v),
            options={"component_groups": groups[v]} if groups else {},
        )
        unresolved = {
            t for t in ctx.missing if (v, t) not in (unavailable or {}) or history.baseline_pass_rate(t) >= 0.5
        }
        for name in methods:
            vs = (values or {}).get(name, {}).get(group_of(change), [])
            tau = threshold(vs, 0.1) if values is not None else eps_clean
            method = type(get_strategy(name))(eps_clean=tau, exhaustive=True, cover_floor=True)
            fit_key = (name, tuple(ctx.train_variants))
            if fit_key not in fits:
                fits[fit_key] = method.calibrate(ctx)
            method.calibrate = lambda _ctx, fit=fits[fit_key]: fit
            started = time.perf_counter()
            cached = method.model(ctx)
            model_seconds = time.perf_counter() - started
            method.model = lambda _ctx, m=cached: {**m, "S": m["S"].copy()}
            for budget in budgets:
                elapsed, executed, cost, reason, detected = 0.0, [], 0.0, "replay", bool(found)
                if not found and any(ctx.runnable(t) for t in ctx.tests()):
                    started = time.perf_counter()
                    log = method.run(
                        replace(ctx, budget=budget * history.total_cost()),
                        confirmed_oracle(history, v, ctx.prefix, confirm),
                    )
                    enforce_floor_verdict(ctx, log)
                    elapsed = time.perf_counter() - started
                    executed, cost, reason = log.executed, log.cost, log.stop_reason
                    detected = any(not passed and t in revealing for t, passed, _ in log.steps)
                remaining = [t for t in ctx.tests() if ctx.runnable(t) and t not in executed]
                verdict = (
                    "regression"
                    if found or reason == "regression"
                    else "clean"
                    if reason == "clean" or (not remaining and not unresolved)
                    else "inconclusive"
                )
                rows.append(
                    {
                        "variant": v,
                        "strategy": name,
                        "components": len({c.id for c in change.components if c.kind not in {"tool", "line"}}),
                        "budget": budget if math.isfinite(budget) else None,
                        "is_regression": bool(revealing),
                        "detected": detected,
                        "reason": reason,
                        "verdict": verdict,
                        "remaining": remaining,
                        "tests": executed,
                        "tokens": cost,
                        "cost_fraction": cost / history.total_cost(),
                        "model_seconds": model_seconds,
                        "ordering_seconds": elapsed,
                        "threshold": tau if math.isfinite(tau) else None,
                        "calibration_regressions": len(vs),
                        "learn": ctx.train_variants,
                    }
                )
            print(f"evaluated {v} {name}: {len(cached['comps'])} components", flush=True)
    return rows


def heldout(parent, out):
    history, replays = _load(parent), Replays.load(parent)
    catalog = {c.id: c for c in load_catalog()}
    pool, test = split(list(history.variants))
    learn, calibration = calibration_split(history, pool)
    values = {}
    for name in METHODS:
        print(f"calibrating {name}: {len(learn)} learn, {len(calibration)} calibration", flush=True)
        values[name] = stop_values(history, replays, catalog, learn, calibration, name)
        atomic_json(out.with_name(out.stem + "_calibration.json"), values)
    rows = evaluate(history, replays, catalog, test, lambda _: learn, values, confirm=False)
    atomic_json(
        out,
        {
            "history": str(parent),
            "selection": selection_digest(),
            "learn": learn,
            "calibration": calibration,
            "heldout": test,
            "values": values,
            "oracle": "recorded majority outcome and mean uncached cost; no confirmation assumed",
            "rows": rows,
        },
    )


def load_batches(root, model, variants=None, *, unavailable=None):
    """Load complete frozen-change outcomes and optional batch membership beside the parent history."""
    folder = root / model
    plan, inputs = read_json(root / "plan.json"), read_json(folder / "inputs.json")
    history = History.load(Path(inputs["parent"]))
    earlier = list(history.variants)
    catalog = {c.id: c for c in load_catalog()}
    replays, groups, members = [], {}, {}
    for case in plan["cases"]:
        v = case["id"]
        if variants is not None and v not in variants:
            continue
        history.changesets[v] = ChangeSet.from_dict(read_json(root / "sources" / v / "changeset.json"))
        history.mutation_meta[v] = {"members": case["members"]}
        history.variants[v] = {}
        groups[v], members[v] = case.get("component_groups", {}), case["members"]
        # A custom refactoring member may exist only in the frozen plan; grouping needs its components.
        for member, ids in groups[v].items():
            if member not in history.changesets:
                path = root / "members" / member / "changeset.json"
                history.changesets[member] = (
                    ChangeSet.from_dict(read_json(path))
                    if path.exists()
                    else ChangeSet(member, [], [c for c in history.changesets[v].components if c.id in ids])
                )
        replay = read_json(folder / "replays" / f"{v}.json")
        replays.extend(replay)
        for row in replay:
            if row["replayed"]:
                stats = history.variants[v].setdefault(row["test_id"], RunStats(row["test_id"]))
                stats.add({**row, "stand_in": True})
    unavailable = unavailable or {}
    received_missing = set()
    for path in folder.glob("worker*/cases/*.json"):
        part = read_json(path)
        if part["phase"] != "record" or part["variant"] not in members:
            continue
        if not part["complete"]:
            pair = part["variant"], part["test"]
            if (
                pair not in unavailable
                or part["observations"]
                or history.baseline_pass_rate(part["test"]) >= 0.5
                or file_digest(path) != unavailable[pair]
            ):
                raise ValueError(f"incomplete observation: {path}")
            received_missing.add(pair)
            continue
        stats = history.variants[part["variant"]].setdefault(part["test"], RunStats(part["test"]))
        for observation in part["observations"]:
            stats.add(observation["record"])
    expected_missing = {pair for pair in unavailable if pair[0] in members}
    if (
        received_missing != expected_missing
        or {(v, t) for v in members for t in history.missing(v)} != expected_missing
    ):
        raise ValueError("missing outcomes differ from the documented baseline-failing pairs")
    baseline_passed = {
        t for t in history.test_ids() if history.baseline_pass_rate(t) >= 0.5 and history.passes_unchanged(t)
    }
    return history, Replays(replays, baseline_passed=baseline_passed), catalog, members, groups, earlier


def live(root, model, out):
    history, replays, catalog, members, groups, earlier = load_batches(root, model)

    def train(v):
        permitted = history.training_variants(v, members[v])
        return [name for name in earlier if name in permitted]

    rows = evaluate(history, replays, catalog, list(members), train, groups=groups)
    atomic_json(
        out,
        {
            "model": model,
            "selection": selection_digest(),
            "rows": rows,
            "stopping": "first confirmed failure or exhaustion/budget; no small-change threshold transfer",
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["heldout", "live"])
    parser.add_argument("--model", choices=["gemma", "qwen"], required=True)
    parser.add_argument("--root", type=Path, default=Path("runs/scalability"))
    args = parser.parse_args()
    if args.command == "heldout":
        heldout(Path(f"runs/{args.model}8_gen"), args.root / f"{args.model}_heldout.json")
    else:
        live(args.root, args.model, args.root / f"{args.model}_live_evaluation.json")


if __name__ == "__main__":
    main()
