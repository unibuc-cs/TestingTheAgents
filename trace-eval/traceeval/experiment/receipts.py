"""Receipts of ``traceeval check --check-evidence``: the check's live runs, with their coverage and answers,
saved so that a later ``traceeval refresh --from-check`` of the same app can use them instead of new runs. A
receipt is used only when its app, catalog, parent recording, serving setup and call limit are the refresh's."""

import hashlib
import json
from pathlib import Path

from .generations import atomic_json, baseline_identity
from .live import Observation
from .manifest import catalog_digest, tree_digest
from .replay_first import cassette_path


class CheckRecorder:
    """The check's runner, in ``live.CaseRunner``'s place, when the check saves a receipt: each run is made as a
    refresh makes it (``refresh.ProbeRunner``: behind the parent's cassette, with line coverage) and added to the
    receipt at ``path`` as it ends. The runs of ``--isolate`` have a runner of their own and are not saved."""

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
        # what the runs are valid for: a refresh compares each of these with its own (``read_receipt``)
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
        """One run of ``case`` on ``sut``, as ``CaseRunner.once`` makes it, made again once when it is invalid. A
        run with an outcome is added to the receipt, which is saved after every run; the app, catalog and parent
        must stay what the receipt says, before and after each run."""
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
        """The app, catalog and parent must still be those the receipt was started with: it holds runs of one app."""
        if (
            tree_digest(self.source) != self.receipt["app"]
            or catalog_digest() != self.receipt["catalog"]
            or baseline_identity(self.parent) != self.receipt["parent_identity"]
        ):
            raise ValueError("the checked source, parent or catalog changed while collecting evidence")


def read_receipt(path, config):
    """The receipt at ``path``, for a refresh of configuration ``config``: its digest, which the refresh keeps so
    that a resume uses the same receipt, and its runs by test; (None, {}) without a path. A receipt is refused as a
    whole, never used in part: when the refresh cannot reuse answers, when its app, catalog, parent, serving setup
    or call limit differ from the refresh's, or when it holds a run with no outcome."""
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
