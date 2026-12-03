"""Freeze a sparse-fault follow-up: broad code refactors, a prose edit, and at most one injected fault.

Earlier generated recordings select candidate members; fitting uses only the exact-serving parent history.
Calibration and evaluation have disjoint fault and prose members. New outcomes never filter the frozen plan.
Use scalability_live.py to replay and record this plan. No workspace application or catalog is modified.
"""

import argparse
import ast
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

from traceeval.experiment.generations import atomic_json, baseline_identity
from traceeval.experiment.history import History
from traceeval.experiment.manifest import baseline_copy, catalog_digest, selection_digest, tree_digest
from traceeval.experiment.replay_first import Replays
from traceeval.mutation import Mutation, get_mutation, materialize_variant
from traceeval.mutation.generator import generated, kind_of


def meaningful(change):
    return {c.id for c in change.components if c.kind not in {"tool", "line"}}


def return_refactors(root):
    """Extract one return expression per eligible function into a fresh local variable.

    Skip nested functions, generators and frame/local introspection. The expression is evaluated once and
    the same object is returned. Whole-line anchors are applied in descending order within each source file.
    """
    candidates = []
    forbidden = {"locals", "globals", "vars", "eval", "exec", "inspect", "_getframe"}
    for path in sorted(root.rglob("*.py")):
        source, rel = path.read_text(encoding="utf-8"), path.relative_to(root).as_posix()
        lines, tree = source.splitlines(keepends=True), ast.parse(source)
        functions = [(n.name, n) for n in tree.body if isinstance(n, ast.FunctionDef)]
        functions += [
            (f"{cls.name}.{n.name}", n)
            for cls in tree.body
            if isinstance(cls, ast.ClassDef)
            for n in cls.body
            if isinstance(n, ast.FunctionDef)
        ]
        for name, function in functions:
            nodes = list(ast.walk(function))
            names = {n.id for n in nodes if isinstance(n, ast.Name)}
            names |= {n.attr for n in nodes if isinstance(n, ast.Attribute)}
            names |= {name for n in nodes if isinstance(n, (ast.Global, ast.Nonlocal)) for name in n.names}
            if names & (forbidden | {"_return_value"}):
                continue
            if any(isinstance(n, (ast.Yield, ast.YieldFrom, ast.AsyncFunctionDef, ast.ClassDef)) for n in nodes):
                continue
            if sum(isinstance(n, ast.FunctionDef) for n in nodes) != 1:
                continue
            for node in nodes:
                if not isinstance(node, ast.Return) or node.value is None or node.lineno != node.end_lineno:
                    continue
                old = lines[node.lineno - 1]
                indent = old[: node.col_offset]
                if indent.strip() or old[node.col_offset :].strip() != ast.get_source_segment(source, node):
                    continue
                expression = ast.get_source_segment(source, node.value)
                new = f"{indent}_return_value = {expression}\n{indent}return _return_value\n"
                candidates.append({"component": f"code:{rel}::{name}", "edit": ("lines", rel, node.lineno, old, new)})
                break
    return candidates


def choose_faults(pool, count, rng):
    """Sample round-robin across mutation kinds so common operators do not fill the entire study."""
    groups = defaultdict(list)
    for variant in sorted(pool):
        groups[kind_of(variant)].append(variant)
    for rows in groups.values():
        rng.shuffle(rows)
    selected = []
    while len(selected) < count:
        kinds = [k for k, rows in groups.items() if rows]
        if not kinds:
            raise ValueError("not enough eligible distinct fault candidates")
        rng.shuffle(kinds)
        for kind in kinds:
            selected.append(groups[kind].pop())
            if len(selected) == count:
                break
    rng.shuffle(selected)
    return selected


def prepare(out, seed):
    if (out / "plan.json").exists():
        raise ValueError("plan already frozen; use a new directory")
    parents = {m: Path(f"runs/{m}8_exact") for m in ("gemma", "qwen")}
    prior_paths = {m: Path(f"runs/{m}8_gen") for m in parents}
    prior = {m: History.load(p) for m, p in prior_paths.items()}
    prior_replays = {m: Replays.load(p) for m, p in prior_paths.items()}
    source = baseline_copy(parents["gemma"])
    source_hash = tree_digest(source)
    assert all(tree_digest(baseline_copy(p)) == source_hash for p in [*parents.values(), *prior_paths.values()])
    mutations, refactors = generated(source), return_refactors(source)
    common = set.intersection(*(set(h.variants) for h in prior.values()))
    prose = sorted(
        v for v in common if kind_of(v) == "rewrap" and all(not h.revealing_tests(v) for h in prior.values())
    )
    faults = []
    for v in sorted(common):
        change = prior["gemma"].changesets[v]
        if not 1 <= len(meaningful(change)) <= 4 or any(c.kind == "skill" for c in change.components):
            continue
        if all(
            h.revealing_tests(v)
            and not h.missing(v)
            and not any(h.baseline_pass_rate(t) >= 0.5 for t in prior_replays[m].new_failures(v))
            for m, h in prior.items()
        ):
            faults.append(v)
    if len(prose) < 4:
        raise ValueError("too few previously passing prose candidates")
    rng = random.Random(seed)
    rng.shuffle(prose)
    selected_faults = choose_faults(faults, 32, rng)
    prose_sets = {"calibration": prose[: len(prose) // 2], "evaluation": prose[len(prose) // 2 :]}
    plan = {
        "protocol": "sparse-batches-v1",
        "seed": seed,
        "source": source_hash,
        "selection": selection_digest(),
        "catalog": catalog_digest(),
        "parents": {m: {"path": str(p.resolve()), "identity": baseline_identity(p)} for m, p in parents.items()},
        "candidate_evidence": {
            m: {"path": str(p.resolve()), "identity": baseline_identity(p)} for m, p in prior_paths.items()
        },
        "eligible_faults": faults,
        "eligible_prose": sorted(prose),
        "prose_split": prose_sets,
        "scope": "controlled refactors and prose rewrapping; "
        "zero or one fault candidate selected using earlier outcomes",
        "training": {},
        "cases": [],
    }
    for role_index, role in enumerate(("calibration", "evaluation")):
        selected = selected_faults[16 * role_index : 16 * (role_index + 1)]
        for size_index, target in enumerate((12, 24)):
            for index in range(12):
                fault = selected[8 * size_index + index] if index < 8 else None
                excluded = {e[1] for e in mutations[fault].edits} if fault else set()
                text = rng.choice([v for v in prose_sets[role] if not excluded & {e[1] for e in mutations[v].edits}])
                fault_components = meaningful(prior["gemma"].changesets[fault]) if fault else set()
                count = target - len(fault_components) - 1
                available = [r for r in refactors if r["edit"][1] not in excluded]
                chosen = rng.sample(available, count)
                edits = sorted((r["edit"] for r in chosen), key=lambda e: (e[1], -e[2]))
                rid = "refactor_" + hashlib.sha256(json.dumps(edits).encode()).hexdigest()[:16]
                name = f"sparse_{role}_{target}_{index:02}"
                members = [rid, text] + ([fault] if fault else [])
                mutation = Mutation(
                    name,
                    "batch",
                    "Broad return-value refactor with prose rewrapping and optional fault",
                    None,
                    edits + mutations[text].edits + (mutations[fault].edits if fault else []),
                    members,
                )
                path, change = materialize_variant(mutation, out / "sources", baseline=source)
                components = meaningful(change)
                refactor_ids = {r["component"] for r in chosen}
                groups = {rid: sorted(refactor_ids), text: sorted(meaningful(prior["gemma"].changesets[text]))}
                if fault:
                    groups[fault] = sorted(fault_components)
                assert components == set().union(*(set(ids) for ids in groups.values()))
                assert len(components) == target
                plan["cases"].append(
                    {
                        "id": name,
                        "role": role,
                        "target": target,
                        "components": target,
                        "members": members,
                        "fault": fault,
                        "prose": text,
                        "source": tree_digest(path),
                        "component_groups": groups,
                        "refactors": chosen,
                        "group": "text the model reads",
                    }
                )
                print(f"prepared {name}: {target} components, fault={fault}", flush=True)
    member_sets = {
        role: set().union(*(set(c["members"]) for c in plan["cases"] if c["role"] == role)) for role in prose_sets
    }
    assert not member_sets["calibration"] & member_sets["evaluation"]
    assert len({c["source"] for c in plan["cases"]}) == len(plan["cases"])
    excluded = set.union(*member_sets.values())
    member_hashes = {}
    for member in sorted(excluded & mutations.keys()):
        path, _ = materialize_variant(mutations[member], out / "members", baseline=source)
        member_hashes[member] = tree_digest(path)
    plan["member_source_hashes"] = member_hashes
    plan["excluded_training_aliases"] = {}
    earlier_hashes = {}
    for model, parent in parents.items():
        history = History.load(parent)
        learn = set(history.variants) - excluded
        for case in plan["cases"]:
            learn.intersection_update(history.training_variants(case["id"], case["members"]))
        for variant in sorted(learn):
            if variant not in earlier_hashes:
                path, change = materialize_variant(get_mutation(variant), out / "members", baseline=source)
                assert meaningful(change) == meaningful(history.changesets[variant])
                earlier_hashes[variant] = tree_digest(path)
        aliases = {v for v in learn if earlier_hashes[v] in set(member_hashes.values())}
        learn -= aliases
        plan["excluded_training_aliases"][model] = sorted(aliases)
        plan["training"][model] = sorted(learn)
    atomic_json(out / "plan.json", plan)
    print(f"frozen {len(plan['cases'])} batches; learn={ {m: len(v) for m, v in plan['training'].items()} }")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("runs/sparse_batches"))
    parser.add_argument("--seed", type=int, default=20261201)
    args = parser.parse_args()
    prepare(args.out, args.seed)
