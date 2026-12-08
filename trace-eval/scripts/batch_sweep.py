"""Build and evaluate a seeded sample of batches whose members edit disjoint files.

Create twenty batches of sizes two through eight, including benign-only controls. Register them for
this process; record adds results to an existing history, and check runs one batch through the live checker.

    python scripts/batch_sweep.py list
    python scripts/batch_sweep.py record runs/gemma8_batches [reps] [workers]
    python scripts/batch_sweep.py check runs/gemma8_batches batch_sweep_2_1 [budget]"""

from __future__ import annotations

import random
import sys
from pathlib import Path

from traceeval.mutation.catalog import BATCHES, MUTATIONS, Mutation, batch

EXCLUDED = {"benign_code_comment_docstring", "benign_config_comments_reordered"}
SIZES = [2, 2, 2, 3, 3, 3, 4, 4, 4, 5, 5, 5, 6, 6, 6, 7, 7, 7, 8, 8]


def _files(m: Mutation) -> set[str]:
    return {e[1] for e in m.edits}


def _draw(rng: random.Random, pool: list[Mutation], size: int) -> list[Mutation] | None:
    """Members in drawing order with pairwise disjoint files; None when the shuffled pool cannot fill the size."""
    order = pool[:]
    rng.shuffle(order)
    chosen: list[Mutation] = []
    used: set[str] = set()
    for m in order:
        if _files(m) & used:
            continue
        chosen.append(m)
        used |= _files(m)
        if len(chosen) == size:
            return chosen
    return None


def draw_sweep() -> list[Mutation]:
    """The twenty batches, the same every time."""
    rng = random.Random(0)
    pool = [m for m in MUTATIONS if m.id not in EXCLUDED and not any(e[0] == "custom" for e in m.edits)]
    benign = [m for m in pool if not m.expected_regression]
    benign_only = set(rng.sample([i for i, s in enumerate(SIZES) if s <= len(benign)], 4))
    seen: set[frozenset[str]] = set()
    out: list[Mutation] = []
    count: dict[int, int] = {}
    for i, size in enumerate(SIZES):
        source = benign if i in benign_only else pool
        while True:
            members = _draw(rng, source, size)
            if members is None:
                continue
            key = frozenset(m.id for m in members)
            if key not in seen:
                seen.add(key)
                break
        count[size] = count.get(size, 0) + 1
        description = f"Batch-size sweep: {size} catalog changes drawn at random" + (
            ", harmless ones only." if i in benign_only else "."
        )
        out.append(batch(f"batch_sweep_{size}_{count[size]}", description, [m.id for m in members]))
    return out


SWEEP = draw_sweep()


def record(workdir: Path, reps: int, workers: int) -> None:
    """Add batch results to workdir using the existing baseline and cassette.

    Run the suite ``reps`` times per batch with up to ``workers`` concurrent tests.
    Completed batches are skipped when resuming."""
    from traceeval.experiment.runner import record_mutants

    BATCHES.extend(SWEEP)  # so that the recorder finds the batches by id, as it finds the catalog's
    ids = [m.id for m in SWEEP]
    record_mutants(workdir, mutation_ids=ids, reps=reps, backend="vllm", workers=workers, resume=True)


def main(argv: list[str]) -> None:
    if not argv or argv[0] == "list":
        regressions = {m.id: m.expected_regression for m in MUTATIONS}
        for b in SWEEP:
            print(
                f"{b.id:16s} {len(b.members)} members, {sum(regressions[x] for x in b.members)} regressions: "
                f"{', '.join(b.members)}"
            )
    elif argv[0] == "record":
        record(Path(argv[1]), int(argv[2]) if len(argv) > 2 else 5, int(argv[3]) if len(argv) > 3 else 32)
    elif argv[0] == "check":
        from traceeval.experiment.check import check

        BATCHES.extend(SWEEP)  # so that the check finds the batch by id, as it finds the catalog's
        check(argv[2], Path(argv[1]), float(argv[3]) if len(argv) > 3 else 0.2, "vllm")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
