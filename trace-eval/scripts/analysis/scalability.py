"""Measure inference capacity and prepare outcome-independent batches for live scalability validation.

Run profile for time/allocation measurements, or prepare to freeze larger catalog batches and their sources.
No live model calls are made here. The original source snapshots and recordings are read-only inputs.
"""

import argparse
import json
import platform
import random
import statistics
import time
import tracemalloc
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from traceeval.experiment.generations import atomic_json
from traceeval.experiment.manifest import baseline_copy, selection_digest, tree_digest
from traceeval.mutation import materialize_variant
from traceeval.mutation.catalog import MUTATIONS, batch
from traceeval.mutation.changeset import ChangedComponent, ChangeSet
from traceeval.selection.adaptive_bayes import AdaptiveBayes
from traceeval.selection.factorized import AdaptiveFactorized, AdaptiveGrouped


def meaningful(change):
    return {c.id for c in change.components if c.kind not in {"tool", "line"}}


def profile(out, repetitions=7):
    rows = []
    for k in (4, 8, 16, 32, 64, 128, 256):
        rng = np.random.default_rng(20261130 + k)
        sensitivity = np.full((180, k), 0.02)
        for row in sensitivity:
            row[rng.choice(k, min(k, 3), replace=False)] = 0.6
        components = [(ChangedComponent(f"config:c{i}", "config", "config.yaml"), 0.3) for i in range(k)]
        methods = [
            ("exact_cap8", AdaptiveBayes()),
            ("factorized", AdaptiveFactorized()),
            ("grouped", AdaptiveGrouped()),
        ]
        if k <= 16:
            methods.append(("exact_all", AdaptiveBayes(max_components=None)))
        groups = {f"cl{i // 4}": [c.id for c, _ in components[i : i + 4]] for i in range(0, k, 4)}
        for label, method in methods:

            def inputs(_ctx, take=method.max_components or k, components=components, sensitivity=sensitivity):
                return {
                    "comps": components[:take],
                    "S": sensitivity[:, :take].copy(),
                    "fails_anyway": np.full(180, 0.01),
                    "tests": list(range(180)),
                }

            method.model_inputs = inputs
            ctx = SimpleNamespace(options={"component_groups": groups})
            samples = []
            for _ in range(repetitions):
                tracemalloc.start()
                started = time.perf_counter()
                model = method.model(ctx)
                posterior = method.posterior(model)
                assembly = time.perf_counter() - started
                started = time.perf_counter()
                gain = posterior.info_gain()
                decision = time.perf_counter() - started
                _, peak = tracemalloc.get_traced_memory()
                tracemalloc.stop()
                assert np.isfinite(gain).all()
                samples.append(
                    {"assembly_ms": assembly * 1000, "decision_ms": decision * 1000, "peak_mib": peak / 1024**2}
                )
            row = {
                "components": k,
                "tests": 180,
                "method": label,
                **{
                    name: statistics.median(s[name] for s in samples)
                    for name in ("assembly_ms", "decision_ms", "peak_mib")
                },
                "samples": samples,
                "latent_variables": len(posterior.marginals()),
                "joint_states": len(model["hyps"]) if "hyps" in model else None,
            }
            rows.append(row)
            print(f"profile {k:3d} {label:12s}: {row['decision_ms']:8.2f} ms, {row['peak_mib']:7.2f} MiB", flush=True)
    atomic_json(
        out,
        {
            "selection": selection_digest(),
            "environment": {
                "python": platform.python_version(),
                "numpy": np.__version__,
                "os": platform.platform(),
                "processor": platform.processor(),
            },
            "rows": rows,
            "measurement": f"median of {repetitions} repetitions of one decision, 180 tests; "
            "traced Python/NumPy allocation, not process RSS; timings include tracing overhead",
        },
    )


def prepare(parent, out):
    if (out / "plan.json").exists():
        raise ValueError("a frozen plan already exists; choose a fresh output directory")
    source = baseline_copy(parent)
    pool, changes = [], {}
    for m in MUTATIONS:
        path = parent / "variants" / m.id / "changeset.json"
        if not path.exists() or any(e[0] == "custom" for e in m.edits):
            continue
        cs = ChangeSet.from_dict(json.loads(path.read_text(encoding="utf-8")))
        if meaningful(cs):
            pool.append(m)
            changes[m.id] = cs
    cases = []
    for target in (8, 16, 32):
        for seed in (0, 1):
            rng = random.Random(1000 * target + seed)
            for _attempt in range(1000):
                order = rng.sample(pool, len(pool))
                chosen, used, ids = [], set(), set()
                for m in order:
                    files = {e[1] for e in m.edits}
                    if files & used:
                        continue
                    chosen.append(m.id)
                    used.update(files)
                    ids.update(meaningful(changes[m.id]))
                    if len(ids) >= target:
                        break
                if len(ids) >= target:
                    break
            else:
                raise ValueError(f"catalog cannot form a disjoint batch with {target} components")
            cases.append((f"scale_{target}_{seed}", target, seed, chosen))
    benign, files = [], set()
    for m in sorted(pool, key=lambda m: m.id):
        touched = {e[1] for e in m.edits}
        if m.expected_regression is False and not (files & touched):
            benign.append(m.id)
            files.update(touched)
    cases.append(("scale_benign", None, None, benign))
    plan = {
        "parent": str(parent.resolve()),
        "source": tree_digest(source),
        "selection": selection_digest(),
        "cases": [],
    }
    for name, target, seed, members in cases:
        mutation = batch(name, "Outcome-independent scalability batch", members)
        path, cs = materialize_variant(mutation, out / "sources", baseline=source)
        row = {
            "id": name,
            "target": target,
            "seed": seed,
            "members": members,
            "components": len(meaningful(cs)),
            "source": tree_digest(path),
            "component_groups": {mid: sorted(meaningful(changes[mid])) for mid in members},
        }
        plan["cases"].append(row)
        print(f"prepared {name}: {len(members)} changelists, {row['components']} components", flush=True)
    atomic_json(out / "plan.json", plan)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("profile")
    p.add_argument("--out", type=Path, default=Path("runs/scalability/profile.json"))
    p.add_argument("--repetitions", type=int, default=7)
    p = commands.add_parser("prepare")
    p.add_argument("--parent", type=Path, default=Path("runs/gemma8_exact"))
    p.add_argument("--out", type=Path, default=Path("runs/scalability"))
    args = parser.parse_args()
    if args.command == "profile":
        if args.repetitions < 1:
            parser.error("--repetitions must be positive")
        profile(args.out, args.repetitions)
    else:
        prepare(args.parent, args.out)


if __name__ == "__main__":
    main()
