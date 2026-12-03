"""Save covered check observations and reuse them only when source, parent and serving provenance match."""

import hashlib
import json
from pathlib import Path

from .generations import atomic_json, baseline_identity
from .live import Observation
from .manifest import catalog_digest, tree_digest
from .replay_first import cassette_path


class CheckRecorder:
    """The check's ordinary live probes, with coverage and answers saved separately from diagnosis."""

    def __init__(self, source, parent, backend, serving_id, path, max_calls=128):
        from .refresh import ProbeRunner, serving_identity

        self.path, self.source, self.parent = Path(path).resolve(), Path(source).resolve(), parent
        if self.path.exists():
            raise ValueError("check evidence already exists; choose a new output file")
        if self.source in self.path.parents:
            raise ValueError("save check evidence outside the application snapshot")
        if not serving_id:
            raise ValueError("--check-evidence requires an explicit --serving-id")
        self.backend, self.max_calls = backend, max_calls
        self.seconds = 0.0
        self.runner_type = ProbeRunner
        self.receipt = {
            "format": "traceeval-check-v1",
            "app": tree_digest(source),
            "catalog": catalog_digest(),
            "parent_identity": baseline_identity(parent),
            "serving": serving_identity(backend, serving_id),
            "max_calls": max_calls,
            "live_tokens": 0,
            "observations": [],
        }
        atomic_json(self.path, self.receipt)

    def once(self, sut, case, variant, again=False):
        before = self.receipt["live_tokens"]
        runner = self.runner_type(sut, self.backend, self.max_calls)
        for _ in range(2):
            self.validate_inputs()
            result = runner.run(case, cassette_path(self.parent))
            self.seconds += result["record"]["latency_ms"] / 1000
            self.receipt["live_tokens"] += result["record"]["live_tokens"]
            self.validate_inputs()
            if not result["reason"]:
                self.receipt["observations"].append(result)
            atomic_json(self.path, self.receipt)
            if result["reason"] != "infrastructure":
                break
        spent = self.receipt["live_tokens"] - before
        record = result["record"]
        outcome = result["reason"] or ("pass" if record["passed"] else f"FAIL {','.join(record['failed_checks'])}")
        print(f"  {case.id:22s} {outcome:40s} {spent:>7,.0f} tokens", flush=True)
        return Observation(record, spent, result["replayed"], result["reason"])

    def validate_inputs(self):
        if (
            tree_digest(self.source) != self.receipt["app"]
            or catalog_digest() != self.receipt["catalog"]
            or baseline_identity(self.parent) != self.receipt["parent_identity"]
        ):
            raise ValueError("the checked source, parent or catalog changed while collecting evidence")


def read_receipt(path, config):
    """Freeze one optional receipt and reject incompatible evidence instead of partially guessing its meaning."""
    if path is None:
        return None, {}
    raw = Path(path).read_bytes()
    receipt = json.loads(raw)
    if receipt.get("format") != "traceeval-check-v1" or not config["reuse"]:
        raise ValueError("check evidence requires a compatible incremental refresh")
    for key in ("app", "catalog", "parent_identity", "serving", "max_calls"):
        if receipt.get(key) != config[key]:
            raise ValueError(f"check evidence has incompatible {key}")
    observations = {}
    for result in receipt["observations"]:
        if result["reason"] or result["record"]["classification"] == "INFRA_INVALID":
            raise ValueError("check evidence contains an invalid observation")
        observations.setdefault(result["record"]["test_id"], []).append(result)
    return hashlib.sha256(raw).hexdigest(), observations
