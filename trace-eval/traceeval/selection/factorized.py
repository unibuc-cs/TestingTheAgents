"""Run the adaptive method on every changed component, with one probability each (``adaptive_factorized``).

``adaptive_bayes`` keeps a weight for every combination of broken components, 2^k of them, so it keeps only the
likeliest few. Here each component has its own probability of being broken: the state grows linearly and no
component is dropped. Under the method's noisy-OR likelihood (a test fails if any broken component it depends on
makes it fail) this is exact while tests pass, because passes keep the components independent, and so are the
marginals after the first failure. A test is ranked by the sum of its information gains about each component, a
lower bound on its gain about the joint state. A clean-stop threshold must be set on this method's own values
(experiment/stopping.py).

``adaptive_grouped`` does the same for a batch, with one probability per member change (changelist) instead of
one per component. Method: docs/RESEARCH_PLAN.md §3.1, "Scaling the adaptive order"."""

import numpy as np

from .adaptive_bayes import AdaptiveBayes
from .strategies import register


def binary_entropy(p):
    """The entropy, in nats, of a yes/no outcome of probability ``p``."""
    p = np.clip(p, 1e-15, 1 - 1e-15)
    return -p * np.log(p) - (1 - p) * np.log1p(-p)


class FactorizedPosterior:
    """Each changed component's probability of being broken (``q``), independent while tests pass. The run must
    end at the first failure: its exact marginals are kept for the blame, and P(broken) is fixed then."""

    def __init__(self, model):
        self.model = model
        # the prior of each component, or of each group (``factor_prior``, set by ``adaptive_grouped``)
        self.q = np.array(model.get("factor_prior", [p for _, p in model["comps"]]), dtype=float)
        self.failed = False
        self.final_risk = None  # P(broken), once a test has failed

    @property
    def p_broken(self):
        """P(broken) = 1 - P(no component is broken); after a failure, the value fixed then."""
        if self.final_risk is not None:
            return self.final_risk
        with np.errstate(divide="ignore"):
            return float(-np.expm1(np.log1p(-self.q).sum()))

    def predictions(self, sensitivity, fails_anyway):
        """For tests with sensitivities ``sensitivity`` (a row per test) and P(fails anyway) ``fails_anyway``:
        P(the test passes), and each component's probability of being broken after a pass and after a fail."""
        s = np.clip(sensitivity, 0, 0.999)
        denominator = 1 - s * self.q
        p_pass = (1 - fails_anyway) * np.exp(np.log(denominator).sum(axis=-1))
        if_pass = self.q * (1 - s) / denominator
        if_fail = (self.q - p_pass[..., None] * if_pass) / np.maximum(1 - p_pass[..., None], 1e-15)
        return p_pass, np.clip(if_pass, 0, 1), np.clip(if_fail, 0, 1)

    def info_gain(self):
        """For every test, the sum over components of what its outcome is expected to tell about each (in nats)."""
        if self.failed:
            raise ValueError("factorized inference requires stopping at the first failure")
        p, yes, no = self.predictions(self.model["S"], self.model["fails_anyway"])
        gain = binary_entropy(self.q) - p[:, None] * binary_entropy(yes) - (1 - p[:, None]) * binary_entropy(no)
        return np.maximum(gain.sum(axis=1), 0.0)

    def observe(self, i, passed):
        """Update on test ``i``'s outcome. A failure ends the independence, so P(broken) is fixed at its exact value
        then: one minus the probability that nothing is broken, given the failure."""
        if self.failed:
            raise ValueError("factorized inference requires stopping at the first failure")
        p, yes, no = self.predictions(self.model["S"][i], self.model["fails_anyway"][i])
        if not passed:
            clean = np.prod(1 - self.q) * self.model["fails_anyway"][i] / max(1 - float(p), 1e-15)
            self.final_risk = float(1 - clean)
            self.failed = True
        self.q = yes if passed else no

    def regression(self):
        """The run's regression stop: a test that passes on the original app failed, so P(broken) = 1."""
        self.final_risk = 1.0

    def refresh_row(self, i):
        # nothing to do: ``predictions`` reads the current sensitivities, near-duplicate discounts included
        pass

    def marginals(self):
        """Each component's probability of being broken, for the blame."""
        return self.q


@register
class AdaptiveFactorized(AdaptiveBayes):
    """The adaptive method with every changed component kept and the factorized state above: a test is ranked by
    the sum of its information gains about each component."""

    name = "adaptive_factorized"

    def __init__(self, **settings):
        super().__init__(max_components=None, **settings)

    def model(self, ctx):
        """``model_inputs`` alone: there are no joint hypotheses to enumerate."""
        return self.model_inputs(ctx)

    def posterior(self, model):
        return FactorizedPosterior(model)


@register
class AdaptiveGrouped(AdaptiveFactorized):
    """The factorized method for a batch: one probability per member change (changelist) instead of one per
    component, so that the blame names the member the outcomes point at.

    The groups (label -> component ids) come from ``ctx.options["component_groups"]`` or, failing that, from the
    batch's recorded members; a single change is one group. A component in no group stays on its own; a component
    in two groups is an error."""

    name = "adaptive_grouped"

    def model(self, ctx):
        m = self.model_inputs(ctx)
        columns = {c.id: i for i, (c, _) in enumerate(m["comps"])}
        groups = ctx.options.get("component_groups")
        if groups is None:
            members = ctx.history.mutation_meta.get(ctx.change.variant, {}).get("members", [])
            if any(member not in ctx.history.changesets for member in members):
                raise ValueError("grouped ordering needs the change set of every batch member")
            groups = (
                {member: ctx.history.changesets[member].ids() for member in members}
                if members
                else {ctx.change.variant: set(columns)}
            )
        # each group's columns among the changed components; then every component in no group, on its own
        assigned, packed = set(), []
        for label, ids in groups.items():
            present = sorted(set(ids) & columns.keys())
            if assigned.intersection(present):
                raise ValueError("changelist groups must have disjoint component ids")
            if present:
                packed.append((label, [columns[cid] for cid in present]))
                assigned.update(present)
        packed.extend((cid, [i]) for cid, i in columns.items() if cid not in assigned)
        priors = np.array([p for _, p in m["comps"]])
        group_priors, sensitivities = [], []
        for _, indices in packed:
            prior = 1 - np.prod(1 - priors[indices])  # P(at least one component of the group is broken)
            group_priors.append(prior)
            # the group's sensitivity for each test: P(the test fails | at least one component of the group is broken)
            sensitivities.append((1 - np.prod(1 - m["S"][:, indices] * priors[indices], axis=1)) / prior)
        m["factor_prior"] = group_priors
        m["blame_ids"] = [label for label, _ in packed]
        m["S"] = np.column_stack(sensitivities) if packed else np.zeros((len(m["tests"]), 0))
        return m
