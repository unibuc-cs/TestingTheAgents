"""Choose each next test by the information it is expected to give per token, from a posterior over which changed
components are broken: the proposed method (``adaptive_bayes``). Its five steps, numbered so in the code:

1. Hypotheses: each changed component is broken or not, with a prior by kind (``PRIOR``). The posterior covers
   all 2^k combinations, so only the ``max_components`` likeliest components take part.
2. Likelihood: S[t, c] = P(test t fails | component c is broken), the sensitivities. They combine the reveal
   ratio of c's kind (how often a test that such a change reaches fails, learned on the other recorded changes),
   the test's own record, how often its baseline runs used c, how close its text is to the change, and whether
   its author declared c.
3. Policy: the next test is the one with the most expected information per token, weighted by its risk. Each
   outcome updates the posterior; after a pass, the near-duplicates of the test count for less.
4. Stopping: at the first failure (rule 2 of base.py); clean when P(broken), the probability that some component
   is broken, falls below ``eps_clean``; or when no test is left that can run, fit the budget or change P(broken).
5. Mandatory coverage: before a run without a regression ends, a test for each mandatory property the change may
   affect (or, with ``cover_floor``, the cheapest set of tests that covers every changed component as well),
   within the budget.

The default ``eps_clean`` (0.05, used by offline comparisons) promises no miss rate: ``traceeval check`` passes
minus infinity, or with ``--miss-rate`` a threshold set on recorded regressions (experiment/stopping.py).
Confirming a failure is the caller's business. Method: docs/RESEARCH_PLAN.md §3.1."""

import math
from dataclasses import replace
from itertools import product

import numpy as np

from .base import ExecutionLog, SelectionContext, Strategy, matches
from .strategies import CostAware, change_text, register, tfidf_relevance, tokens

# step 1: the prior probability that a changed component of this kind is broken
PRIOR = {
    "code": 0.5,
    "tool": 0.5,
    "skill": 0.5,
    "config": 0.45,
    "agent": 0.45,
    "agent-prompt": 0.15,
    "tool-schema": 0.15,  # what the model is told about a tool: text it reads, like an agent's prompt
    "skill-prose": 0.12,
    "fixture": 0.3,
    "other": 0.3,
}
# step 2: the reveal ratio of a kind of change, the share of the tests it reaches that it makes fail, before any
# learning (``calibrate`` learns it from the other recorded changes). code:line = the tests that ran a changed line,
# code:fn = the tests that only called the changed function or module
DEFAULT_REVEAL = {
    "code:line": 0.12,
    "code:fn": 0.03,
    "skill": 0.30,
    "agent": 0.30,
    "config": 0.12,
    "agent-prompt": 0.05,
    "tool-schema": 0.05,
    "skill-prose": 0.05,
    "fixture": 0.3,
    "other": 0.2,
}


def _kind_key(comp) -> str:
    """The bucket a component's reveal ratio is learned in: its kind, and for an agent the field as well, since an
    agent's triggers and its tools break tests differently."""
    if comp.kind == "agent" and "." in comp.id:
        return "agent." + comp.id.split(".", 1)[1]
    return comp.kind


def _reach(comp) -> tuple[str, ...]:
    """The dependency ids through which a non-code component reaches a test: the items an agent's tool or skill
    list lost, when the change set names them ("removed: tool:x"), since only the runs that used one of them can
    notice; otherwise the component itself or its base (agent:x.tools -> agent:x)."""
    if comp.detail.startswith("removed: "):
        return tuple(comp.detail.split()[1:])
    return (comp.id, comp.base)


@register
class AdaptiveBayes(Strategy):
    """The proposed method (module docstring), with an exact posterior over at most ``max_components`` changed
    components."""

    name = "adaptive_bayes"

    def __init__(
        self,
        eps_clean=0.05,
        max_components=8,
        indirect=0.02,
        risk_tilt=0.25,
        duplicate_discount=0.35,
        prior_strength=2.0,
        text="overlap",
        cover_mandatory=True,
        exhaustive=False,
        cover_floor=False,
    ):
        """Configure inference, sensitivity estimates, test ranking and stopping constraints."""
        self.eps_clean = eps_clean  # step 4: "clean" once P(broken) falls below this
        self.max_components = max_components  # step 1: 2^k hypotheses, so k stays small
        self.indirect = indirect  # step 2: the sensitivity of a test with no known link to the component
        self.risk_tilt = risk_tilt  # step 3: how much a riskier test is preferred
        self.duplicate_discount = duplicate_discount  # step 3: factor on a near-duplicate's sensitivity after a pass
        self.prior_strength = prior_strength  # padding of a test's record (step 2): a short record moves little
        self.text = text  # how a test's text is compared with the change (step 2): "overlap", "tfidf" or "none"
        self.cover_mandatory = cover_mandatory  # test every mandatory property the change may affect (step 5)
        # step 5 as the coverage floor: also every changed component, by the cheapest set of tests that covers it all
        self.cover_floor = cover_floor
        # go on through the tests that can no longer move the probability, cheapest first, instead of ending
        # "uninformative" (step 4): with a threshold set on recorded changes, a run that is not stopped by it
        # must end with every runnable test run
        self.exhaustive = exhaustive

    # ------------------------------------------------------------------ step 1: hypotheses
    def components(self, ctx):
        """The changed components we reason about, with their prior. tool: and line: ids are other views of a
        code change (its adapter, its lines), not separate causes; line hits come back in the sensitivities."""
        comps, seen = [], set()
        # one hypothesis per distinct component, with the prior of its kind
        for c in ctx.change.components:
            if c.kind in ("tool", "line") or c.id in seen:
                continue
            seen.add(c.id)
            comps.append((c, PRIOR.get(c.kind, 0.3)))
        comps.sort(key=lambda cp: -cp[1])  # with too many components, keep the likeliest culprits
        return comps[: self.max_components]

    # ------------------------------------------------------------------ step 2: sensitivities
    @staticmethod
    def impacted(ctx, change, comp) -> dict[str, set[str]]:
        """The tests that look impacted by ``comp`` before anything runs, in three buckets: those that executed one
        of its changed lines ("line"), those that only called its function or module ("fn"), and, for any other
        kind of component, those whose dependencies it matches ("match")."""
        out = {"line": set(), "fn": set(), "match": set()}
        # the changed lines of the component's file: running one is the finest observed link to the change
        lines = [c for c in change.components if c.kind == "line" and c.file == comp.file]
        for t in ctx.tests():
            # observed dependencies: everything the test exercised in at least one baseline run
            deps = ctx.history.deps(t)
            # a code component has two buckets: ran a changed line, or only called the changed function or module
            if comp.kind == "code":
                if any(c.id in deps for c in lines):
                    out["line"].add(t)
                elif matches(comp, deps):
                    out["fn"].add(t)
            # any other component: the test used it, or one of the items its list lost
            elif any(d in deps for d in _reach(comp)):
                out["match"].add(t)
        return out

    def calibrate(self, ctx) -> tuple[dict[str, float], dict[tuple[str, str], list[float]]]:
        """The method's learning step: reveal ratios measured on the other recorded changes
        (``ctx.train_variants``, never the one under test), per kind of component and per test. A test that runs a
        broken component does not always fail; these ratios measure how often it does. (The name is the method's
        own: it has nothing to do with the calibration changes of experiment/stopping.py.)

        Per kind (bucket): |revealing tests among impacted tests| / |impacted tests|, averaged over changes.
        Per test and bucket: [changes it revealed, changes an impacted test would reveal on average], summed over
        the training changes that impacted it through that bucket. The second number is the change's own reveal
        rate, so revealing a change that breaks almost every test it touches adds little to a test's record."""
        # sums: bucket -> the reveal ratio of each training change that impacted tests through it
        sums: dict[str, list[float]] = {}
        # record: (test, bucket) -> [O, E], the two counts of the test's lift (step 2)
        record: dict[tuple[str, str], list[float]] = {}
        # one pass per other recorded change; its revealing tests (the ground truth of that change: majority
        # outcome flipped from pass on the baseline to fail on the changed copy) are what everything is measured on
        for v in ctx.train_variants:
            change = ctx.history.changesets.get(v)
            if change is None:
                continue
            revealing = ctx.history.revealing_tests(v)
            touched: dict[str, set[str]] = {}  # bucket -> tests this change impacted through it
            for comp in change.components:
                if comp.kind in ("line", "tool"):
                    continue
                imp = self.impacted(ctx, change, comp)
                if comp.kind == "code":
                    # two buckets: running a changed line is much stronger evidence than calling the function
                    for sub in ("line", "fn"):
                        if imp[sub]:
                            sums.setdefault(f"code:{sub}", []).append(len(revealing & imp[sub]) / len(imp[sub]))
                            touched.setdefault(f"code:{sub}", set()).update(imp[sub])
                elif imp["match"]:
                    sums.setdefault(_kind_key(comp), []).append(len(revealing & imp["match"]) / len(imp["match"]))
                    touched.setdefault(_kind_key(comp), set()).update(imp["match"])
            for bucket, tests in touched.items():  # once per change, however many of its components hit the test
                rate = len(revealing & tests) / len(tests)  # how often an impacted test revealed this change
                for t in tests:
                    # The test's record on this bucket: [changes it revealed, changes an average impacted test
                    # would have revealed]. A change that broke most of the tests it touched adds nearly 1 to
                    # both numbers, so revealing it is no distinction; a change that only this test caught adds 1
                    # to the first and little to the second, which is what raises the test's lift later.
                    seen = record.setdefault((t, bucket), [0.0, 0.0])
                    seen[0] += t in revealing
                    seen[1] += rate
        # the reveal ratio per bucket (r_kind of the paper); a bucket no training change touched keeps its default
        ratios = dict(DEFAULT_REVEAL)
        for k, vals in sums.items():
            # the mean over changes, padded like the test records: a ratio learned from one or two changes stays
            # near the default of its kind (agent.tools falls back to agent), and it is kept off 0 and 1
            prior = DEFAULT_REVEAL.get(k, DEFAULT_REVEAL.get(k.split(".", 1)[0], 0.2))
            mean = (sum(vals) + self.prior_strength * prior) / (len(vals) + self.prior_strength)
            ratios[k] = max(0.01, min(0.9, mean))
        return ratios, record

    @staticmethod
    def lexical_relevance(ctx) -> dict[str, float]:
        """Per test, how much vocabulary it shares with the change text (0..1, the closest test gets 1)."""
        # the change's words: its changed code lines, its component ids without the kind prefix, its diff
        qt = set(
            tokens(
                " ".join(c.detail for c in ctx.change.components if c.kind == "line")
                + " "
                + " ".join(c.id.split(":", 1)[1] for c in ctx.change.components)
                + " "
                + change_text(ctx.change)
            )
        )
        rel = {}
        for t in ctx.tests():
            tt = set(tokens(ctx.catalog[t].text()))
            rel[t] = len(qt & tt) / math.sqrt(max(1, len(qt)) * max(1, len(tt)))  # cosine of the two word sets
        mx = max(rel.values()) or 1.0
        return {t: v / mx for t, v in rel.items()}

    def text_relevance(self, ctx) -> dict[str, float]:
        """Per test, 0..1: how close its text is to the change, by the measure ``text`` names. "none" gives every
        test the middle value, so text plays no part (an ablation)."""
        if self.text == "none":
            return {t: 0.5 for t in ctx.tests()}
        if self.text == "tfidf":
            rel = tfidf_relevance(ctx)
            mx = max(rel.values()) or 1.0
            return {t: v / mx for t, v in rel.items()}  # the closest test gets 1, as with word overlap
        return self.lexical_relevance(ctx)

    def sensitivity(self, ctx, t, comp, lex, ratios, record) -> float:
        """Step 2: P(test t fails | component comp is broken), the reveal ratio x the test's lift x how often its
        runs used the component x the text tilt, kept inside [0.02, 0.9]."""
        # observed dependencies, each with how often the baseline runs exercised it (the coverage factor)
        freq = ctx.history.baseline[t].dep_frequency
        deps = set(freq)
        # the author declared the component (or its base) as a dependency of the test
        declared = matches(comp, ctx.catalog[t].declared_components())
        tilt = 0.5 + lex + (0.5 if declared else 0.0)  # text relevance [0.5, 1.5] + declared bonus

        def own(bucket, ratio):
            """The bucket's reveal ratio times this test's lift on it: the changes it revealed over the changes an
            average impacted test would have revealed, both padded with prior_strength so that a short record
            moves the lift little (a lift of 1 = an average test)."""
            revealed, expected = record.get((t, bucket), (0.0, 0.0))
            return ratio * (revealed + self.prior_strength) / (expected + self.prior_strength)

        # base = calibrated reveal ratio x how often the baseline runs exercised the component
        base = None
        # a code component: the changed-line ratio times how often the most-run changed line of the file ran; a
        # test that only called the function gets the weaker code:fn ratio, with no coverage factor
        if comp.kind == "code":
            hit = [
                freq[c.id] for c in ctx.change.components if c.kind == "line" and c.file == comp.file and c.id in deps
            ]
            if hit:
                base = own("code:line", ratios["code:line"]) * max(hit)
            elif matches(comp, deps):
                base = own("code:fn", ratios["code:fn"])
        # any other component: the ratio of its bucket times how often the test used it, or one of the items it lost
        elif any(d in deps for d in _reach(comp)):
            # an agent field without training data of its own falls back to the ratio of its kind
            ratio = ratios.get(_kind_key(comp), ratios.get(comp.kind, 0.2))
            base = own(_kind_key(comp), ratio) * max(freq[d] for d in _reach(comp) if d in deps)
        # sensitivity = reveal ratio x lift x coverage x tilt, kept inside [0.02, 0.9] so that no outcome is certain
        if base is not None:
            return min(0.9, max(0.02, base * tilt))
        if declared:  # declared by the test's author but never observed: half the reveal ratio
            return min(0.9, max(0.02, 0.5 * ratios.get("code:line" if comp.kind == "code" else comp.kind, 0.1)))
        return self.indirect

    # ------------------------------------------------------------------ model assembly
    def model_inputs(self, ctx) -> dict:
        """What steps 2 to 4 need, short of the joint hypotheses: the components and tests, the sensitivities, and
        for each test its P(fails anyway), cost, risk weight and near-duplicates."""
        comps, tests = self.components(ctx), ctx.tests()
        k = len(comps)
        # P(test fails with nothing broken): 1 for a test the model already fails on the original app; the floor
        # keeps every outcome possible, so that no single result rules a hypothesis out completely
        fails_anyway = np.array([max(0.01, 1.0 - ctx.history.baseline_pass_rate(t)) for t in tests])
        # the inputs of the four factors: text relevance (tilt), reveal ratios and the tests' records (lift)
        lex, (ratios, record) = self.text_relevance(ctx), self.calibrate(ctx)
        # S[t, c] = P(test t fails | component c is broken), the sensitivity of step 2
        S = (
            np.array([[self.sensitivity(ctx, t, c, lex[t], ratios, record) for c, _ in comps] for t in tests])
            if k
            else np.zeros((len(tests), 0))
        )
        # near-duplicate tests: same agents and tools in the first baseline run, same fault profile and dataset
        groups: dict[tuple, list[int]] = {}
        for i, t in enumerate(tests):
            run0 = ctx.history.baseline[t].runs[0]
            sig = (
                tuple(run0.get("agents", [])),
                tuple(sorted(set(run0.get("tools", [])))),
                ctx.catalog[t].fault_profile,
                ctx.catalog[t].dataset,
            )
            groups.setdefault(sig, []).append(i)
        return {
            "comps": comps,
            "tests": tests,
            "fails_anyway": fails_anyway,
            "S": S,
            "groups": groups,
            # test index -> its signature, to find the near-duplicates of a test that just passed
            "group_of": {i: g for g, members in groups.items() for i in members},
            # expected tokens of each test, the denominator of the policy (step 3)
            "cost": np.array([ctx.cost(t) for t in tests]),
            # risk weight of each test: 1 for a low-risk case, 1 + 3 x risk_tilt for a critical one
            "risk": np.array([1.0 + self.risk_tilt * (ctx.catalog[t].severity - 1.0) for t in tests]),
        }

    def model(self, ctx) -> dict:
        """``model_inputs`` and step 1's hypotheses: every combination of broken components, with its prior."""
        model = self.model_inputs(ctx)
        comps = model["comps"]
        hyps = np.array(list(product([0, 1], repeat=len(comps))), dtype=float) if comps else np.zeros((1, 0))
        prior = np.ones(len(hyps))
        for j, (_comp, pi) in enumerate(comps):
            prior *= np.where(hyps[:, j] > 0, pi, 1 - pi)
        return {**model, "hyps": hyps, "prior": prior}

    def posterior(self, model):
        """The posterior steps 3 and 4 update: exact, over every hypothesis (``EnumeratedPosterior``)."""
        return EnumeratedPosterior(self, model)

    # ------------------------------------------------------------------ inference helpers
    @staticmethod
    def p_fail_matrix(S, fails_anyway, hyps):
        """P(test fails | hypothesis) for every test x hypothesis:
        1 - (1 - fails_anyway) * prod_{broken c} (1 - S_tc). A test passes only if it would pass on the original
        app and none of the broken components makes it fail."""
        return 1.0 - (1.0 - fails_anyway)[:, None] * np.exp(np.log1p(-np.clip(S, 0, 0.999)) @ hyps.T)

    @staticmethod
    def _entropy(P):
        """Entropy of each distribution along the last axis; a zero probability contributes nothing."""
        with np.errstate(divide="ignore", invalid="ignore"):
            return -np.where(P > 1e-12, P * np.log(P), 0.0).sum(axis=-1)

    def info_gain(self, post, p_fail):
        """Expected reduction of posterior entropy for every test, over its two possible outcomes."""
        pf = np.clip(p_fail @ post, 1e-12, 1 - 1e-12)  # P(test fails) under the current posterior
        # the posterior after each of the two outcomes, by Bayes' rule
        post_if_fail = (p_fail * post[None, :]) / pf[:, None]
        post_if_pass = ((1 - p_fail) * post[None, :]) / (1 - pf)[:, None]
        gain = self._entropy(post) - (pf * self._entropy(post_if_fail) + (1 - pf) * self._entropy(post_if_pass))
        return np.maximum(gain, 0.0)

    # ------------------------------------------------------------------ steps 3 to 5: run and stop
    def run(self, ctx: SelectionContext, oracle, stopping: bool = True, exhaustive: bool | None = None) -> ExecutionLog:
        """Steps 3 to 5: run tests one by one through ``oracle``. ``stopping=False`` (used by ``order``) disables
        the early stops; ``exhaustive`` overrides the strategy's own setting for this run (``trajectory``)."""
        exhaustive = self.exhaustive if exhaustive is None else exhaustive
        log = ExecutionLog(self.name)
        m = self.model(ctx)
        tests, cost, risk, fails_anyway = m["tests"], m["cost"], m["risk"], m["fails_anyway"]
        if not m["comps"]:  # no component to reason about
            log.stop_reason = "no_components"
            return log
        if not tests:
            log.stop_reason = "exhausted"
            return log
        S = m["S"]
        post = self.posterior(m)
        # each test runs at most once: confirming a failure by running it again is the caller's business
        ran = np.zeros(len(tests), dtype=bool)
        # the tests that can be run at all (``ctx.runnable``): they pass on the original app, the replay has not
        # given their outcome on the changed copy, and the recording has a valid run of them
        able = np.array([ctx.runnable(t) for t in tests])
        remaining = ctx.budget
        # step 3: pick the test with the best information per token, run it, update; step 4 decides when to stop
        while True:
            if stopping and post.p_broken < self.eps_clean:
                log.stop_reason = "clean"
                break
            if stopping and not (able & ~ran).any():  # every test that can be run has run, and passed
                log.stop_reason = "exhausted"
                break
            # best information per token, weighted by risk; tests that cannot or need not run are ruled out
            gain = post.info_gain()
            score = gain * risk / cost
            score[ran | ~able | (cost > remaining) | (gain <= 1e-9)] = -1.0
            i = int(np.argmax(score))
            if score[i] <= 0:
                # no test left that could move the probabilities; with ``exhaustive`` the cheapest of those that
                # can still be run goes next
                left = np.flatnonzero(able & ~ran & (cost <= remaining)) if exhaustive else []
                if not len(left):
                    log.stop_reason = "budget" if remaining < cost.min() else "uninformative"
                    break
                i = int(left[np.argmin(cost[left])])
            # run it on the changed copy, through the oracle (``base.Oracle``)
            passed, spent, post = self._observe(oracle, log, tests, i, ran, post)
            remaining -= spent
            if stopping and not passed and fails_anyway[i] < 0.5:  # it passed on the original app: step 4
                post.regression()
                log.stop_reason = "regression"
                break
            if passed:  # near-duplicates of a passed test are correlated evidence: discount them
                for j in m["groups"][m["group_of"][i]]:
                    if j != i and not ran[j]:
                        S[j] *= self.duplicate_discount
                        post.refresh_row(j)
            if remaining <= 0:
                log.stop_reason = "budget"
                break
        # step 5: after a run that ended clean, on budget or uninformative, the coverage floor or the
        # mandatory-coverage rule
        if stopping and self.cover_floor and log.stop_reason != "regression":
            post = self._cover_floor(ctx, oracle, log, m, ran, remaining, post)
        elif stopping and self.cover_mandatory and log.stop_reason != "regression":
            post = self._cover_mandatory(ctx, oracle, log, m, ran, remaining, post, fails_anyway)
        # the verdict's probability: the final P(broken), given the outcomes
        log.p_broken = post.p_broken
        labels = m.get("blame_ids", [c.id for c, _ in m["comps"]])
        log.blame = sorted(zip(labels, map(float, post.marginals()), strict=True), key=lambda cp: -cp[1])
        return log

    @staticmethod
    def _observe(oracle, log, tests, i, ran, post):
        """Record P(broken) before a test (``log.trace``), run the test and update the posterior with its outcome."""
        log.trace.append(post.p_broken)
        passed, spent = oracle(tests[i])
        ran[i] = True
        log.steps.append((tests[i], passed, spent))
        post.observe(i, passed)
        return passed, spent, post

    @staticmethod
    def _cover_mandatory(ctx, oracle, log, m, ran, remaining, post, fails_anyway):
        """Step 5, the mandatory-coverage rule: a run that found no regression does not end before every mandatory
        property the change may affect (``coverage.affected_properties``) has a test, the cheapest that checks it,
        while the budget allows. Only tests that pass on the original app count: one that fails there checks
        nothing. A failure is a regression, as in step 4, and ends the run. Returns the posterior."""
        from traceeval.catalog import load_properties
        from traceeval.experiment.coverage import affected_properties

        tests, cost, props = m["tests"], m["cost"], load_properties()
        # the properties the tests run so far already check; with replay-first, so do the tests whose outcome the
        # replay gave (they passed: a replayed failure of a test that passes on the original app ends the check
        # before any test runs)
        checked = {p for i in np.flatnonzero(ran) for p in ctx.catalog[tests[i]].properties}
        known = [t for i, t in enumerate(tests) if t in ctx.replayed and fails_anyway[i] < 0.5]
        checked |= {p for t in known for p in ctx.catalog[t].properties}
        # the properties the change may affect, from the components it touched and the tests that exercise them
        affected = affected_properties(ctx.change, ctx.history, ctx.catalog, props)
        # each mandatory one still unchecked gets the cheapest unrun test that checks it and passes on the original app
        for pid in sorted(p for p in affected if props[p].mandatory):
            options = [
                i
                for i in range(len(tests))
                if not ran[i]
                and cost[i] <= remaining
                and fails_anyway[i] < 0.5
                and ctx.runnable(tests[i])
                and pid in ctx.catalog[tests[i]].properties
            ]
            if pid in checked or not options:
                continue
            i = min(options, key=lambda j: cost[j])
            passed, spent, post = AdaptiveBayes._observe(oracle, log, tests, i, ran, post)
            remaining -= spent
            checked |= set(ctx.catalog[tests[i]].properties)
            if not passed:  # a regression, as in step 4
                post.regression()
                log.stop_reason = "regression"
                break
        return post

    @staticmethod
    def _cover_floor(ctx, oracle, log, m, ran, remaining, post):
        """Step 5 as the coverage floor (``coverage.coverage_floor``): a run that found no regression does not end
        before the cheapest set of tests that covers every changed component and every affected mandatory property
        has run, while the budget allows. The tests already run, and with replay-first those whose outcome the replay
        gave, count as covering. A failure is a regression, as in step 4, and ends the run. Returns the posterior."""
        from traceeval.catalog import load_properties
        from traceeval.experiment.coverage import coverage_floor

        tests, cost = m["tests"], m["cost"]
        index = {t: i for i, t in enumerate(tests)}
        # covering already: the tests run so far, and those the replay settled that pass on the original app
        known = [
            t for i, t in enumerate(tests) if ran[i] or (t in ctx.replayed and ctx.history.baseline_pass_rate(t) >= 0.5)
        ]
        candidates = [t for i, t in enumerate(tests) if not ran[i] and ctx.runnable(t)]
        floor = coverage_floor(ctx.change, ctx.history, ctx.catalog, load_properties(), candidates, known, ctx.cost)
        for t in floor:
            i = index[t]
            if cost[i] > remaining:  # the budget keeps this one out; a cheaper one may still fit
                continue
            passed, spent, post = AdaptiveBayes._observe(oracle, log, tests, i, ran, post)
            remaining -= spent
            if not passed:  # a regression, as in step 4
                post.regression()
                log.stop_reason = "regression"
                break
        return post

    def order(self, ctx):
        """A fixed order for the prioritization metrics (APFD: how early the failures come): the tests in the order
        the method runs them if every test passes, with no stop, then the tests it never chose, in the
        ``cost_aware`` order."""
        unlimited = replace(ctx, budget=float("inf"))
        executed = self.run(unlimited, lambda t: (True, ctx.cost(t)), stopping=False).executed
        seen = set(executed)
        return executed + [t for t in CostAware().order(ctx) if t not in seen]

    def trajectory(self, ctx) -> list[tuple[str, float]]:
        """Every runnable test in the order the method runs them while each one passes, with P(broken) just before
        it runs. A threshold above P(broken) at a regression's first revealing test would call that regression
        clean: this is what thresholds are set on (``experiment/stopping.py``). The tests that can no longer change
        P(broken) come last, cheapest first."""
        unlimited = replace(ctx, budget=float("inf"))
        log = self.run(unlimited, lambda t: (True, ctx.cost(t)), stopping=False, exhaustive=True)
        return list(zip(log.executed, log.trace, strict=True))


class EnumeratedPosterior:
    """The exact posterior of ``adaptive_bayes``: a weight for every hypothesis of step 1, updated by Bayes' rule
    after each outcome. ``FactorizedPosterior`` (factorized.py) offers the same calls."""

    def __init__(self, method, model):
        self.method, self.model = method, model
        self.weights = model["prior"].copy()
        # P(test fails | hypothesis), for every test and hypothesis
        self.likelihood = method.p_fail_matrix(model["S"], model["fails_anyway"], model["hyps"])

    @property
    def p_broken(self):
        """P(broken): 1 minus the weight of the first hypothesis, the one in which nothing is broken."""
        return float(1.0 - self.weights[0])

    def info_gain(self):
        """For every test, the information its outcome is expected to give about the hypotheses."""
        return self.method.info_gain(self.weights, self.likelihood)

    def observe(self, i, passed):
        """Bayes' rule on test ``i``'s outcome."""
        self.weights *= (1 - self.likelihood[i]) if passed else self.likelihood[i]
        self.weights /= self.weights.sum() or 1e-12

    def regression(self):
        """The run's regression stop: a test that passes on the original app failed, so something is broken."""
        self.weights[0] = 0.0

    def refresh_row(self, i):
        """Recompute test ``i``'s likelihoods after its sensitivities changed (a near-duplicate's discount)."""
        m = self.model
        self.likelihood[i] = self.method.p_fail_matrix(m["S"][i : i + 1], m["fails_anyway"][i : i + 1], m["hyps"])[0]

    def marginals(self):
        """Each component's probability of being broken, for the blame."""
        return self.weights @ self.model["hyps"]


# The same method with another text measure (step 2) or another step 5, each registered under its own name so that
# an evaluation can compare them (``--strategies``); none is in the default comparison.
@register
class AdaptiveBayesTfidf(AdaptiveBayes):
    """Text compared by the TF-IDF similarity of the ir_tfidf strategy instead of word overlap."""

    name = "adaptive_bayes_tfidf"

    def __init__(self):
        super().__init__(text="tfidf")


@register
class AdaptiveBayesNoText(AdaptiveBayes):
    """No text at all: only coverage, history and declarations decide (an ablation)."""

    name = "adaptive_bayes_notext"

    def __init__(self):
        super().__init__(text="none")


@register
class AdaptiveBayesNoMandatory(AdaptiveBayes):
    """Without the mandatory-coverage rule (step 5): an ablation, to measure what the rule costs and adds."""

    name = "adaptive_bayes_nomandatory"

    def __init__(self):
        super().__init__(cover_mandatory=False)


@register
class AdaptiveBayesFloor(AdaptiveBayes):
    """Step 5 as the coverage floor: no clean verdict before every changed component and affected mandatory
    property is covered, by the cheapest set of tests that does it (``coverage.coverage_floor``)."""

    name = "adaptive_bayes_floor"

    def __init__(self):
        super().__init__(cover_floor=True)
