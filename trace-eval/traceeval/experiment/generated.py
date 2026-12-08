"""Replay the generated changes (mutation/generator.py) against the recording's cassette, with no model
(``traceeval replay-first --generated``).

Each change is applied to a temporary copy of the recording's own copy of the original app, and the recording's
tests run on it against the original app's answers. A test whose request the cassette lacks diverges: the change
reaches it, and recording or checking the change would need the model for it.

``replay_generated`` writes history/generated.jsonl: the original app first, then one line per change, with its
changed files, its components and the replay of each test. ``Generated`` reads it back for the report. The
changes are replayed in worker processes, and their temporary copies are removed."""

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

# what a test's row keeps of its replay (``replay_first.replay_suite``)
ROW = ("test_id", "replayed", "passed", "failed_checks", "requests", "tokens", "diverged_in")


def generated_path(workdir: Path) -> Path:
    """Where a recording keeps the replays of its generated changes: one line per change."""
    return Path(workdir) / "history" / "generated.jsonl"


def _replay_one(job: tuple[str, str | None, str, list[str]]) -> dict:
    """One line of generated.jsonl, a worker process's task: a generated change replayed on the recording's tests.
    ``job``: the recording, the change's id (None: the original app itself), the engine the cassette is keyed by,
    and the tests."""
    workdir, mid, engine, tests = job
    workdir, tests = Path(workdir), set(tests)
    cases = [c for c in load_catalog() if c.id in tests]
    original = baseline_copy(workdir)
    # The changes are generated from the recording's copy of the original app: a generated change's edits name a
    # line and the text expected there, so it applies only to the app it was generated from.
    change = generated(original)[mid] if mid else None
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        sut_dir, cs = materialize_variant(change, Path(tmp), baseline=original)
        try:
            sut = load_sut(sut_dir)
        except Exception as exc:  # noqa: BLE001 - whatever importing the changed app raises
            # A copy that cannot be imported fails every test, with no model call: each row is a replayed failure.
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
    """Replay the original app and the generated changes, ``workers`` at a time, each in a process of its own, and
    write ``history/generated.jsonl``. ``per_kind`` keeps that many changes of each kind, sampled with ``seed``. No
    model is called."""
    workdir = Path(workdir)
    engine = recording_engine(workdir)
    tests = list(dict.fromkeys(r["test_id"] for r in read_jsonl(workdir / "history" / "baseline.jsonl")))
    changes = list(generated(baseline_copy(workdir)).values())
    if per_kind is not None:
        changes = sample(changes, per_kind, seed)
    jobs = [(str(workdir), mid, engine, tests) for mid in [None, *(m.id for m in changes)]]
    out = generated_path(workdir)
    with ProcessPoolExecutor(max_workers=min(workers, os.cpu_count() or 1)) as pool, open(out, "w") as fh:
        for line in pool.map(_replay_one, jobs):  # in the order of the jobs, whatever order they finish in
            fh.write(json.dumps(line, default=str) + "\n")
    return out


class Generated:
    """``history/generated.jsonl`` as the report reads it: each generated change by id (``changes``), and the
    replays of the tests on it (``replays``, with the original app as "baseline")."""

    def __init__(self, lines: list[dict]):
        self.changes: dict[str, dict] = {line["id"]: line for line in lines if line["id"] != "baseline"}
        self.replays = Replays([{**row, "variant": line["id"]} for line in lines for row in line["rows"]])

    @classmethod
    def load(cls, workdir: Path) -> "Generated | None":
        """The replays of a recording's generated changes, or None when they have not been replayed."""
        path = generated_path(workdir)
        return cls(read_jsonl(path)) if path.exists() else None

    def changeset(self, mid: str) -> ChangeSet:
        """The change set of generated change ``mid``, without its diff, which the replay file does not keep."""
        line = self.changes[mid]
        return ChangeSet.from_dict({"variant": mid, "files": line["files"], "components": line["components"]})
