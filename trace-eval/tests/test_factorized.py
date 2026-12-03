"""Check scalable inference against exhaustive probabilities and exercise faults beyond the old component cap."""

import math
import random
from itertools import product

import numpy as np
import pytest

from traceeval.catalog.loader import EvalCase
from traceeval.experiment.history import History
from traceeval.experiment.history import TestStats as RunStats
from traceeval.experiment.stopping import calibration_split
from traceeval.mutation.changeset import ChangedComponent, ChangeSet
from traceeval.selection import SelectionContext
from traceeval.selection.adaptive_bayes import AdaptiveBayes, EnumeratedPosterior
from traceeval.selection.factorized import AdaptiveFactorized, AdaptiveGrouped, FactorizedPosterior


def probabilities(k, seed=13):
    rng = np.random.default_rng(seed)
    comps = [
        (ChangedComponent(f"config:c{i}", "config", "config.yaml"), p) for i, p in enumerate(rng.uniform(0.05, 0.7, k))
    ]
    hyps = np.array(list(product([0, 1], repeat=k)), dtype=float)
    prior = np.prod(np.where(hyps > 0, [p for _, p in comps], [1 - p for _, p in comps]), axis=1)
    return {
        "comps": comps,
        "hyps": hyps,
        "prior": prior,
        "S": rng.uniform(0.02, 0.9, (8, k)),
        "fails_anyway": rng.uniform(0.01, 0.1, 8),
    }


@pytest.mark.parametrize("k", [1, 2, 5, 8])
def test_passes_and_first_failure_match_enumeration(k):
    model = probabilities(k)
    joint = EnumeratedPosterior(AdaptiveBayes(), model)
    compact = FactorizedPosterior(model)
    for i, passed in enumerate([True, True, True, False]):
        assert compact.p_broken == pytest.approx(joint.p_broken, abs=1e-12)
        # Summed marginal information cannot exceed the full joint information.
        assert np.all(compact.info_gain() <= joint.info_gain() + 1e-12)
        if k == 1:
            assert compact.info_gain() == pytest.approx(joint.info_gain(), abs=1e-12)
        joint.observe(i, passed)
        compact.observe(i, passed)
        assert compact.marginals() == pytest.approx(joint.marginals(), abs=1e-12)
        assert compact.p_broken == pytest.approx(joint.p_broken, abs=1e-12)
    with pytest.raises(ValueError, match="first failure"):
        compact.info_gain()


def context(k=12):
    history = History()
    cases, components = {}, []
    for i in range(k):
        t, cid = f"t{i}", f"config:c{i}"
        components.append(ChangedComponent(cid, "config", f"{i}.yaml"))
        cases[t] = EvalCase(id=t, name=t, agent="orchestrator", request=t)
        stats = RunStats(t)
        stats.add(
            {
                "test_id": t,
                "passed": True,
                "classification": "PASS",
                "tokens": 10,
                "deps": [cid],
                "agents": [str(i)],
                "tools": [],
            }
        )
        history.baseline[t] = stats
    return SelectionContext(ChangeSet("batch", components=components), cases, history, 10 * k, random.Random(0))


def test_every_component_can_guide_selection_and_receive_blame():
    ctx = context(40)
    # Only the last component has a highly informative test. It falls outside the exact method's cap.
    method = AdaptiveFactorized(eps_clean=-math.inf, indirect=0, cover_mandatory=False)
    method.sensitivity = lambda _ctx, t, c, *_: 0.9 if t == "t39" and c.id == "config:c39" else 0.01
    model = method.model(ctx)
    assert len(model["comps"]) == 40 and "hyps" not in model
    assert len(AdaptiveBayes().model(ctx)["comps"]) == 8
    calls = []

    def oracle(t):
        calls.append(t)
        return t != "t39", 10

    log = method.run(ctx, oracle)
    assert log.stop_reason == "regression" and log.executed == ["t39"]
    assert {cid for cid, _ in log.blame} == {c.id for c in ctx.change.components}
    assert len(calls) == len(set(calls)) and log.cost <= ctx.budget


def test_duplicate_discount_stays_consistent_with_enumerated_updates():
    model = probabilities(6)
    compact = FactorizedPosterior(model)
    joint = EnumeratedPosterior(AdaptiveBayes(), model)
    compact.observe(0, True)
    joint.observe(0, True)
    model["S"][1] *= 0.35
    compact.refresh_row(1)
    joint.refresh_row(1)
    compact.observe(1, True)
    joint.observe(1, True)
    assert compact.marginals() == pytest.approx(joint.marginals(), abs=1e-12)


def test_grouping_preserves_initial_predictions_and_rejects_overlap():
    ctx = context()
    ctx.options["component_groups"] = {
        "one": [f"config:c{i}" for i in range(6)],
        "two": [f"config:c{i}" for i in range(6, 12)],
    }
    grouped = AdaptiveGrouped(cover_mandatory=False).model(ctx)
    full = AdaptiveFactorized(cover_mandatory=False).model(ctx)
    pg, pf = FactorizedPosterior(grouped), FactorizedPosterior(full)
    assert pg.p_broken == pytest.approx(pf.p_broken)
    assert pg.predictions(grouped["S"], grouped["fails_anyway"])[0] == pytest.approx(
        pf.predictions(full["S"], full["fails_anyway"])[0]
    )
    assert grouped["blame_ids"] == ["one", "two"]
    ctx.options["component_groups"]["two"].append("config:c0")
    with pytest.raises(ValueError, match="disjoint"):
        AdaptiveGrouped().model(ctx)


@pytest.mark.parametrize("method", [AdaptiveFactorized, AdaptiveGrouped])
def test_skips_settled_red_and_missing_cases_and_obeys_budget(method):
    ctx = context()
    ctx.replayed, ctx.missing, ctx.budget = frozenset({"t0"}), frozenset({"t1"}), 20
    ctx.history.baseline["t2"].runs[0]["passed"] = False
    log = method(eps_clean=-math.inf, exhaustive=True, cover_mandatory=False).run(ctx, lambda _: (True, 10))
    assert len(log.executed) == 2 and log.cost == 20
    assert not set(log.executed) & {"t0", "t1", "t2"}


def test_large_state_has_finite_risks_and_scores():
    ctx = context(256)
    m = AdaptiveFactorized().model(ctx)
    p = FactorizedPosterior(m)
    assert np.isfinite(p.info_gain()).all()
    for i in range(8):
        p.observe(i, True)
    assert 0 <= p.p_broken <= 1 and np.isfinite(p.info_gain()).all()


def test_joint_only_failure_remains_detectable_without_early_stopping():
    ctx = context(32)
    ctx.budget = 400
    pair = {"config:c30", "config:c31"}

    def run(active):
        method = AdaptiveFactorized(eps_clean=-math.inf, exhaustive=True, cover_mandatory=False)
        return method.run(ctx, lambda t: (not (t == "t31" and pair <= active), 10))

    assert run({"config:c30"}).stop_reason == "exhausted"
    assert run({"config:c31"}).stop_reason == "exhausted"
    joint = run(pair)
    assert joint.stop_reason == "regression" and joint.steps[-1][:2] == ("t31", False)
    assert joint.cost <= ctx.budget


def test_calibration_keeps_one_training_set_without_overlapping_members(monkeypatch):
    h = History()
    h.variants = {name: {} for name in ["a", "ab", "d", "ac"]}
    h.mutation_meta = {"ab": {"members": ["a", "b"]}, "ac": {"members": ["a", "c"]}}
    monkeypatch.setattr("traceeval.experiment.stopping.split", lambda _: (["a", "ab", "d"], ["ac"]))
    assert calibration_split(h, list(h.variants)) == (["d"], ["ac"])


def test_coverage_floor_runs_even_after_probability_says_clean(monkeypatch):
    ctx = context()
    monkeypatch.setattr("traceeval.experiment.coverage.coverage_floor", lambda *args: ["t11"])
    method = AdaptiveFactorized(eps_clean=1.1, cover_floor=True)
    log = method.run(ctx, lambda _: (False, 10))
    assert log.executed == ["t11"] and log.stop_reason == "regression" and log.cost == 10
