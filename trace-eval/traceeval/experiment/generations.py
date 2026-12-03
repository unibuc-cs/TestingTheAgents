"""Publish baseline generations atomically, verify their identities, and detect stale learning evidence."""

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
    """Replace a file or publish a staged directory, tolerating brief Windows sharing violations."""
    for attempt in range(6):
        try:
            os.replace(source, destination)
            return
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.05 * 2**attempt)


def atomic_json(path, value):
    """Publish one complete JSON document; readers never see a partial pointer or checkpoint."""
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
    """Bind a parent to its actual app, outcomes and answers, independently of mutable training files."""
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
    """Accept a legacy recording, a complete generation, or a store's active pointer."""
    path = Path(path).resolve()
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
    history, store = Path(history).resolve(), Path(store).resolve()
    return {"history": os.path.relpath(history, store), "identity": baseline_identity(history)}


@contextmanager
def store_lock(store):
    """One writer per store; the OS releases the lock even if the writer crashes."""
    store = Path(store)
    store.mkdir(parents=True, exist_ok=True)
    with (store / ".refresh.lock").open("a+b") as stream:
        stream.seek(0, 2)
        if stream.tell() == 0:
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
    """The baseline and serving setup a collection of changed runs must belong to."""
    return {key: manifest.get(key) for key in ("app", "catalog", "model", "judge", "serving")}


def fresh_learning(manifest):
    """Legacy experiments keep their behavior; new generations must collect their own evidence."""
    return not manifest.get("generation") or manifest.get("changes", {}).get("basis") == learning_basis(manifest)
