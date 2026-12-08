"""Replay automatically generated application edits using saved model answers. This is CPU-only work.

mutation/generator.py creates the edits. This module applies each edit to a temporary copy of a recording's
baseline and runs its tests against the saved answers (the cassette). A missing answer marks a test as
reached: that test would need a live model call in a later recording or check.

replay_generated writes history/generated.jsonl: the unchanged baseline first, then one record per edit,
with its changed files, components and per-test replay results. Generated loads those records for the
recorder, evaluator and reports. Worker processes parallelize the CPU work; temporary app copies are removed."""

import json
import os
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from traceeval.catalog import load_catalog
from traceeval.mutation import materialize_variant
from traceeval.mutation.changeset import ChangeSet
from traceeval.mutation.generator import generated, kind_of, sample

from .executor import read_jsonl
from .manifest import baseline_copy
from .replay_first import Replays, cassette_replay, recording_engine
from .sutloader import load_sut

# Fields retained from each test's replay result.
ROW = ("test_id", "replayed", "passed", "failed_checks", "requests", "tokens", "diverged_in")


def generated_path(workdir: Path) -> Path:
    """Path to the recording's generated-change replay results."""
    return Path(workdir) / "history" / "generated.jsonl"


def _replay_one(job: tuple[str, str | None, str, list[str]]) -> dict:
    """Replay one generated edit, or the unchanged baseline, and return its summary record.

    The job contains the recording path, optional edit id, cassette engine and test ids."""
    workdir, mid, engine, tests = job
    workdir, tests = Path(workdir), set(tests)
    cases = [c for c in load_catalog() if c.id in tests]
    original = baseline_copy(workdir)
    # Generate from the saved baseline so every edit matches its source-line anchor.
    change = generated(original)[mid] if mid else None
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        sut_dir, cs = materialize_variant(change, Path(tmp), baseline=original)
        try:
            sut = load_sut(sut_dir)
        except Exception as exc:  # noqa: BLE001 - whatever importing the changed app raises
            # An import failure settles every test without a model call.
            failed = {"replayed": True, "passed": False, "failed_checks": [f"load: {type(exc).__name__}"]}
            rows = [{"test_id": c.id, **failed, "requests": 0, "tokens": 0, "diverged_in": None} for c in cases]
        else:
            try:
                rows = cassette_replay(sut, cases, workdir, engine, mid or "baseline")
            finally:
                sut.unload()
    return {
        "id": mid or "baseline",
        "kind": kind_of(mid) if mid else "baseline",
        "category": change.category if change else "baseline",
        "description": change.description if change else "the original app",
        "files": cs.files,
        "components": [c.__dict__ for c in cs.components],
        "rows": [{k: row[k] for k in ROW} for row in rows],
    }


def replay_generated(workdir: Path, workers: int = 4, per_kind: int | None = None, seed: int = 0) -> Path:
    """Replay edits in CPU worker processes and write ``history/generated.jsonl``.

    ``per_kind`` limits edits of each kind; ``seed`` fixes the sample. No live model calls are made."""
    workdir = Path(workdir)
    engine = recording_engine(workdir)
    tests = list(dict.fromkeys(r["test_id"] for r in read_jsonl(workdir / "history" / "baseline.jsonl")))
    changes = list(generated(baseline_copy(workdir)).values())
    if per_kind is not None:
        changes = sample(changes, per_kind, seed)
    jobs = [(str(workdir), mid, engine, tests) for mid in [None, *(m.id for m in changes)]]
    out = generated_path(workdir)
    with ProcessPoolExecutor(max_workers=min(workers, os.cpu_count() or 1)) as pool, open(out, "w") as fh:
        for line in pool.map(_replay_one, jobs):  # Preserve job order regardless of worker completion order.
            fh.write(json.dumps(line, default=str) + "\n")
    return out


class Generated:
    """Read edit metadata and per-test replays from ``history/generated.jsonl``."""

    def __init__(self, lines: list[dict]):
        self.changes: dict[str, dict] = {line["id"]: line for line in lines if line["id"] != "baseline"}
        self.replays = Replays([{**row, "variant": line["id"]} for line in lines for row in line["rows"]])

    @classmethod
    def load(cls, workdir: Path) -> "Generated | None":
        """Load saved results, or return None if replay has not run."""
        path = generated_path(workdir)
        return cls(read_jsonl(path)) if path.exists() else None

    def changeset(self, mid: str) -> ChangeSet:
        """Reconstruct a change set without diff text, which the replay file omits."""
        line = self.changes[mid]
        return ChangeSet.from_dict({"variant": mid, "files": line["files"], "components": line["components"]})
