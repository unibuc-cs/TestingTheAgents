"""Order tests over all changed components with linear-size probability state.

Under the existing noisy-OR likelihood, passing tests preserve independent component probabilities.
Those updates and the first failure's marginals are exact. Ranking uses the sum of each component's
information gain, a lower bound on joint information gain; it needs its own stopping calibration.
The grouped comparison replaces each changelist's components with one latent fault indicator.
"""

import numpy as np

from .adaptive_bayes import AdaptiveBayes
from .strategies import register


def binary_entropy(p):
    p = np.clip(p, 1e-15, 1 - 1e-15)
    return -p * np.log(p) - (1 - p) * np.log1p(-p)


class FactorizedPosterior:
    """Independent state up to the first failure; retain its exact marginals for the final blame report."""

    def __init__(self, model):
        self.model = model
        self.q = np.array(model.get("factor_prior", [p for _, p in model["comps"]]), dtype=float)
        self.failed = False
        self.final_risk = None

    @property
    def p_broken(self):
        if self.final_risk is not None:
            return self.final_risk
        with np.errstate(divide="ignore"):
            return float(-np.expm1(np.log1p(-self.q).sum()))

    def predictions(self, sensitivity, fails_anyway):
        s = np.clip(sensitivity, 0, 0.999)
        denominator = 1 - s * self.q
        p_pass = (1 - fails_anyway) * np.exp(np.log(denominator).sum(axis=-1))
        if_pass = self.q * (1 - s) / denominator
        if_fail = (self.q - p_pass[..., None] * if_pass) / np.maximum(1 - p_pass[..., None], 1e-15)
        return p_pass, np.clip(if_pass, 0, 1), np.clip(if_fail, 0, 1)

    def info_gain(self):
        if self.failed:
            raise ValueError("factorized inference requires stopping at the first failure")
        p, yes, no = self.predictions(self.model["S"], self.model["fails_anyway"])
        gain = binary_entropy(self.q) - p[:, None] * binary_entropy(yes) - (1 - p[:, None]) * binary_entropy(no)
        return np.maximum(gain.sum(axis=1), 0.0)

    def observe(self, i, passed):
        if self.failed:
            raise ValueError("factorized inference requires stopping at the first failure")
        p, yes, no = self.predictions(self.model["S"][i], self.model["fails_anyway"][i])
        if not passed:
            clean = np.prod(1 - self.q) * self.model["fails_anyway"][i] / max(1 - float(p), 1e-15)
            self.final_risk = float(1 - clean)
            self.failed = True
        self.q = yes if passed else no

    def regression(self):
        self.final_risk = 1.0

    def refresh_row(self, i):
        # Predictions read the current sensitivities directly, including duplicate discounts.
        pass

    def marginals(self):
        return self.q


@register
class AdaptiveFactorized(AdaptiveBayes):
    """Keep every component; approximate ranking by summed marginal information gain."""

    name = "adaptive_factorized"

    def __init__(self, **settings):
        super().__init__(max_components=None, **settings)

    def model(self, ctx):
        return self.model_inputs(ctx)

    def posterior(self, model):
        return FactorizedPosterior(model)


@register
class AdaptiveGrouped(AdaptiveFactorized):
    """Compare changelist-level inference using a disjoint component membership map.

    Read component_groups from context options, or derive it from recorded batch membership.
    A single change forms one group. Unassigned components remain separate; overlaps are rejected.
    Blame identifiers name groups, rather than application dependency identifiers.
    """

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
            prior = 1 - np.prod(1 - priors[indices])
            group_priors.append(prior)
            # Conditional probability of detection given at least one fault in this group.
            sensitivities.append((1 - np.prod(1 - m["S"][:, indices] * priors[indices], axis=1)) / prior)
        m["factor_prior"] = group_priors
        m["blame_ids"] = [label for label, _ in packed]
        m["S"] = np.column_stack(sensitivities) if packed else np.zeros((len(m["tests"]), 0))
        return m
