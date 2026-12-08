"""Keep the registry of strategies by name (``STRATEGIES``) and define the simple baseline orders.

The baselines here: ``full`` (the whole suite) and ``random``; ``declared`` and ``observed``, the tests whose
declared or observed dependencies a change touches; ``ir_tfidf``, by text similarity; ``cost_aware``, by risk,
affinity and failure history per token; ``cheapest`` and ``late_divergence``, reference orders for replay-first.
The proposed adaptive method is in adaptive_bayes.py (and factorized.py), the other strategies to compare with in
adapted.py and extras.py. Every strategy's run keeps the two rules of base.py."""

import math
import re
from collections import defaultdict

from .base import Strategy, affinity, line_hit, weighted_affinity

STRATEGIES: dict[str, Strategy] = {}  # name -> instance, filled by @register
# the default comparison; a strategy not listed here (a variant of the proposed method or of the bandit) runs only
# when named, or with --strategies all
CORE = [
    "full",
    "random",
    "declared",
    "ir_tfidf",
    "observed",
    "observed_diverse",
    "cost_aware",
    "history_ml",
    "casper_slices",
    "risk_aware_ts",
    "adaptive_bayes",
]
# the comparison made replay-first (experiment/replay_first.py): the same strategies, each over the tests the change
# reaches, and two orders that use nothing but what the replay gives, a test's cost and where it diverges
REPLAY_FIRST = [*CORE, "cheapest", "late_divergence"]


def register(cls):
    """Class decorator: one instance per strategy, kept in STRATEGIES under its name."""
    STRATEGIES[cls.name] = cls()
    return cls


def get_strategy(name: str) -> Strategy:
    """The registered instance of the strategy called ``name``."""
    return STRATEGIES[name]


def tokens(text: str) -> list[str]:
    """Lower-cased identifier-like words of at least three characters (snake_case and kebab-case kept whole)."""
    return [w for w in re.findall(r"[a-zA-Z_][a-zA-Z0-9_\-]+", text.lower()) if len(w) > 2]


def change_text(change) -> str:
    """Everything textual about a change: its file names, its component ids and the diff of its code
    (comments, docstrings and blank lines are never part of a change set)."""
    return " ".join(change.files) + " " + " ".join(c.id for c in change.components) + " " + change.diff


@register
class Full(Strategy):
    """The whole suite in the recording's order: the reference, not a method."""

    name = "full"

    def order(self, ctx):
        return list(ctx.tests())


@register
class Random(Strategy):
    """The suite in a random order, drawn with ``ctx.rng``: the baseline every method must beat."""

    name = "random"
    stochastic = True

    def order(self, ctx):
        tests = list(ctx.tests())
        ctx.rng.shuffle(tests)
        return tests


@register
class Declared(Strategy):
    """Select the tests whose hand-written (declared) dependencies name a changed component."""

    name = "declared"

    def order(self, ctx):
        """Riskiest first (the case's ``severity``), then the most changed components declared, then the cheapest;
        the rest is left out."""
        scored = []
        for t in ctx.tests():
            # how many changed components the author's declared dependencies name
            a = affinity(ctx.change, ctx.catalog[t].declared_components())
            if a > 0:
                scored.append((-ctx.catalog[t].severity, -a, ctx.cost(t), t))
        return [t for *_, t in sorted(scored)]


def tfidf_relevance(ctx) -> dict[str, float]:
    """TF-IDF cosine similarity between the change text and each test's text (0..1). The words' weights come
    from the test suite: a word that many tests share counts little."""
    docs = {t: tokens(ctx.catalog[t].text()) for t in ctx.tests()}
    # document frequency: in how many tests each word occurs
    df = defaultdict(int)
    for toks in docs.values():
        for w in set(toks):
            df[w] += 1
    n = len(docs)

    # a text's vector: each word weighs 1 + log(its count in the text) (sublinear tf) times
    # log((n + 1) / (1 + the tests that have it)) (smoothed idf), so a word most tests share weighs little
    def vec(toks):
        tf = defaultdict(int)
        for w in toks:
            tf[w] += 1
        return {w: (1 + math.log(c)) * math.log((n + 1) / (df.get(w, 0) + 1)) for w, c in tf.items()}

    # the change as a query vector, then its cosine with every test's vector
    q = vec(tokens(change_text(ctx.change)))
    qn = math.sqrt(sum(v * v for v in q.values())) or 1.0
    out = {}
    for t, toks in docs.items():
        d = vec(toks)
        dn = math.sqrt(sum(v * v for v in d.values())) or 1.0
        out[t] = sum(q[w] * d[w] for w in q if w in d) / (qn * dn)
    return out


@register
class IRTfidf(Strategy):
    """Rank every test by TF-IDF cosine similarity between the change text and the test text."""

    name = "ir_tfidf"

    def order(self, ctx):
        """Most similar first, the cheaper among equals; every test is ranked, none left out."""
        rel = tfidf_relevance(ctx)
        return sorted(rel, key=lambda t: (-rel[t], ctx.cost(t), t))


@register
class Observed(Strategy):
    """Select the tests whose observed dependencies (what their baseline runs were sent and ran: agents, skills,
    tools, settings read, functions, lines) include a changed component; order by affinity x risk per token."""

    name = "observed"

    def order(self, ctx):
        """Affinity x risk per token, highest first; a test whose traces touched nothing changed is left out."""
        scored = []
        for t in ctx.tests():
            # observed affinity: the changed components the test exercised, weighted by how often (coverage)
            a = weighted_affinity(ctx.change, ctx.history.baseline[t].dep_frequency)
            if a > 0:
                scored.append((-(a * ctx.catalog[t].severity) / ctx.cost(t), t))
        return [t for _, t in sorted(scored)]


@register
class CostAware(Strategy):
    """Rank the whole suite by Risk x (0.05 + ChangeAffinity) x (1 + FailureHistory) / ExpectedTokens:
    affected tests float to the top, cheap ones first; unaffected tests follow so the budget is used."""

    name = "cost_aware"

    def order(self, ctx):
        """Every test gets a score, so the ranking is the whole suite with the affected tests on top."""
        scored = []
        for t in ctx.tests():
            st = ctx.history.baseline[t]
            # ChangeAffinity: the changed components the test's observed dependencies hold, weighted by how often
            a = weighted_affinity(ctx.change, st.dep_frequency)
            if line_hit(ctx.change, st.deps):
                a += 1.0  # it ran a changed line: the strongest evidence that the change reaches it
            # 0.05 keeps unaffected tests in the ranking; 2 - pass_rate is the failure history (1 for a test that
            # passed in every baseline run, up to 2)
            score = ctx.catalog[t].severity * (0.05 + a) * (2.0 - st.pass_rate) / ctx.cost(t)
            scored.append((-score, t))
        return [t for _, t in sorted(scored)]


@register
class Cheapest(Strategy):
    """The suite, cheapest test first: the order that needs nothing but the costs. With replay-first a test costs
    what is left of it after the requests that replay (``ctx.cost``)."""

    name = "cheapest"

    def order(self, ctx):
        return sorted(ctx.tests(), key=lambda t: (ctx.cost(t), t))


@register
class LateDivergence(Strategy):
    """Replay-first only: the tests the change reaches latest first, by the share of the test that replays before
    its first new request (``ctx.prefix``), the cheaper first among equals. Without a replay every share is 0."""

    name = "late_divergence"

    def order(self, ctx):
        def replayed_share(t):
            return ctx.prefix.get(t, 0.0) / max(1.0, ctx.history.cost(t))

        return sorted(ctx.tests(), key=lambda t: (-replayed_share(t), ctx.cost(t), t))
