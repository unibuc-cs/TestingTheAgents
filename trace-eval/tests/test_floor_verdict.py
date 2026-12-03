"""Require the coverage floor for a clean verdict, including when a risk threshold stops first."""

import random

import pytest

from traceeval.catalog.loader import EvalCase
from traceeval.experiment.coverage import enforce_floor_verdict
from traceeval.experiment.history import History
from traceeval.experiment.history import TestStats as RunStats
from traceeval.mutation.changeset import ChangedComponent, ChangeSet
from traceeval.selection import SelectionContext
from traceeval.selection.adaptive_bayes import AdaptiveBayes
from traceeval.selection.factorized import AdaptiveFactorized, AdaptiveGrouped


@pytest.mark.parametrize("method", [AdaptiveBayes, AdaptiveFactorized, AdaptiveGrouped])
@pytest.mark.parametrize("scenario", ["unaffordable", "affordable", "replayed", "regression"])
def test_floor_controls_the_verdict_without_changing_execution(method, scenario):
    history = History()
    stats = RunStats("t0")
    stats.add(
        {
            "test_id": "t0",
            "passed": True,
            "classification": "PASS",
            "tokens": 10,
            "deps": ["config:example"],
            "agents": [],
            "tools": [],
        }
    )
    history.baseline["t0"] = stats
    ctx = SelectionContext(
        ChangeSet("change", components=[ChangedComponent("config:example", "config", "config.yaml")]),
        {"t0": EvalCase(id="t0", name="test", agent="orchestrator", request="test")},
        history,
        10 if scenario in {"affordable", "regression"} else 5,
        random.Random(0),
        replayed=frozenset({"t0"}) if scenario == "replayed" else frozenset(),
    )
    log = method(eps_clean=0.99, cover_floor=True).run(ctx, lambda _: (scenario != "regression", 10))
    steps = list(log.steps)
    cost = log.cost
    enforce_floor_verdict(ctx, log)
    expected = "budget" if scenario == "unaffordable" else "regression" if scenario == "regression" else "clean"
    assert log.stop_reason == expected
    assert log.steps == steps and log.cost == cost
    assert log.executed == ([] if scenario in {"unaffordable", "replayed"} else ["t0"])
