"""Baseline generations (refresh.py): publish them atomically, check that they are still what was published, and
tell whether a generation's recorded changes are its own learning evidence.

A store holds generations, and its ``active.json`` points at the active one. A generation's identity is the
digest of its app, its baseline runs and its cassette (``baseline_identity``); a generation whose files no longer
match the identity it was published with is refused (``resolve_history``)."""

import hashlib
import json
import os
import time
import uuid
from contextlib import contextmanager
from pathlib import Path


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def atomic_replace(source, destination):
    """Move ``source`` onto ``destination`` in one step (a file, or a directory staged beside it), retrying for a
    moment while Windows reports a file in use."""
    for attempt in range(6):
        try:
            os.replace(source, destination)
            return
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.05 * 2**attempt)


def atomic_json(path, value):
    """Write ``value`` as JSON to ``path`` through a temporary file moved into place, so that a reader never sees a
    half-written file (a pointer, a checkpoint)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=1, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        atomic_replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def file_digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def baseline_identity(history):
    """A recording's identity: the digests of its copy of the original app, its baseline runs and its cassette,
    and for a generation those of its refresh configuration and its catalog. The changes recorded on it are left
    out: they can be added after publication."""
    from .manifest import baseline_copy, tree_digest

    history = Path(history)
    identity = {
        "app": tree_digest(baseline_copy(history)),
        "baseline": file_digest(history / "history/baseline.jsonl"),
        "cassette": file_digest(history / "history/cassette.jsonl"),
    }
    if (history / "refresh_config.json").exists():
        identity["configuration"] = file_digest(history / "refresh_config.json")
        identity["catalog"] = tree_digest(history / "catalog", suffixes={".yaml", ".yml"})
    return identity


def resolve_history(path):
    """The recording a path names: a legacy recording, a complete generation, or a store, whose ``active.json``
    names its active generation. A generation must be complete (audited), unchanged since its publication, and of
    the provenance its refresh configuration states."""
    path = Path(path).resolve()
    # a store: its pointer names the active generation, which must still be the one published
    if (path / "active.json").exists():
        pointer = read_json(path / "active.json")
        target = (path / pointer["history"]).resolve()
        if target == path or (target / "active.json").exists():
            raise ValueError("an active pointer must name a recording, not another store")
        path = target
        if baseline_identity(path) != pointer["identity"]:
            raise ValueError("the active baseline changed after publication")
    manifest_path = path / "history/manifest.json"
    manifest = read_json(manifest_path) if manifest_path.exists() else {}
    generation = manifest.get("generation")
    if generation:
        if generation["state"] != "complete":
            raise ValueError("this baseline generation is not complete and audited")
        if baseline_identity(path) != generation["identity"]:
            raise ValueError("the published baseline generation was modified")
        config = read_json(path / "refresh_config.json")
        if any(manifest[key] != config[key] for key in ("app", "catalog", "serving")) or any(
            manifest[key] != config["serving"][key] for key in ("model", "judge")
        ):
            raise ValueError("the published baseline's provenance was modified")
    return path


def pointer(history, store):
    """A store's ``active.json``: the active generation's folder, relative to the store, and its identity."""
    history, store = Path(history).resolve(), Path(store).resolve()
    return {"history": os.path.relpath(history, store), "identity": baseline_identity(history)}


@contextmanager
def store_lock(store):
    """One writer per store; the OS releases the lock even if the writer crashes."""
    store = Path(store)
    store.mkdir(parents=True, exist_ok=True)
    with (store / ".refresh.lock").open("a+b") as stream:
        stream.seek(0, 2)
        if stream.tell() == 0:  # Windows locks bytes of a file: the lock file needs one
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("another refresh is writing this store") from exc
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream, fcntl.LOCK_UN)


def learning_basis(manifest):
    """What a generation's changes must have been recorded on to be its learning evidence: its app, catalog,
    model, judge and serving setup."""
    return {key: manifest.get(key) for key in ("app", "catalog", "model", "judge", "serving")}


def fresh_learning(manifest):
    """Whether the method may learn from a recording's changes: always for a legacy recording; for a generation,
    only when they were recorded on it (``learning_basis``)."""
    return not manifest.get("generation") or manifest.get("changes", {}).get("basis") == learning_basis(manifest)
