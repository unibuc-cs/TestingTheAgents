"""Define what every test-selection strategy shares: its input (``SelectionContext``), its output
(``ExecutionLog``), which change touches which test (``matches``) and the base class (``Strategy``).

A strategy chooses which tests to run on a changed copy of the app, and in what order, within a token budget.
Most give a priority order (``order``) that the default ``run`` walks; an adaptive one overrides ``run`` to choose
each test after seeing the last outcome. A test runs through the oracle (``Oracle``). Every run keeps two rules:

1. A test that fails on the original app is not run: its failure would say nothing about the change.
2. The first failure ends the run: it gives the verdict, and the tests left could add failures but never take
   it back (docs/USER_GUIDE.md §5, "When a test fails").

``ctx.runnable`` applies rule 1 and also leaves out the tests replay-first has settled and those with no valid run;
``ctx.cost`` counts only the part of a test that does not replay. A strategy may learn from the outcomes of other
changed copies (``ctx.train_variants``). It sees the outcomes on the copy under test only through the oracle, and
never sees whether a change is labelled a regression."""

from collections.abc import Callable
from dataclasses import dataclass, field

from traceeval.catalog import EvalCase
from traceeval.mutation.changeset import ChangedComponent, ChangeSet

# Runs one test on the changed copy: test id -> (passed, tokens spent). Offline it draws one of the test's recorded
# runs on that copy (``experiment/evaluate.py``); in ``traceeval check`` it runs the app.
Oracle = Callable[[str], tuple[bool, float]]


@dataclass
class SelectionContext:
    """What a strategy is given for one changed copy: the change, the catalog, the recording, the budget, a random
    generator, the other copies it may learn from and, with replay-first, what the replay settled. The outcomes on
    the copy under test reach it only through the oracle."""

    # the change under test: its components, files and code diff
    change: ChangeSet
    # test id -> its case; the suite is the recording's tests that the catalog still has (``tests``)
    catalog: dict[str, EvalCase]
    # the recording (``traceeval.experiment.history.History``); a strategy reads only its baseline and the changes
    # in ``train_variants``
    history: object
    budget: float  # tokens
    rng: object  # random.Random for this seed and change; only a stochastic strategy uses it
    # the other changed copies a strategy may learn from: never the one under test, nor, for a batch, its members
    # (``History.training_variants``)
    train_variants: list[str] = field(default_factory=list)
    # settings from the caller, such as the evaluation's "seed" and "order_cache" (``Strategy.cached_order``)
    options: dict = field(default_factory=dict)
    # Replay-first (experiment/replay_first.py), empty otherwise. ``replayed``: the tests whose outcome on the
    # changed copy is already known, because every request they make there is one the original app made.
    # ``prefix``: for the other tests, the tokens of the requests that replay before the change reaches the model.
    replayed: frozenset = frozenset()
    prefix: dict[str, float] = field(default_factory=dict)
    # The tests the recording has no valid run of on this changed copy (``History.missing``): the evaluation
    # cannot answer for them, so they are not run. Empty in a live check, where every test can be run.
    missing: frozenset = frozenset()

    def tests(self) -> list[str]:
        """The suite: the recorded tests that the catalog still has, in the order of the recording."""
        return [t for t in self.history.test_ids() if t in self.catalog]

    def cost(self, t: str) -> float:
        """Expected cost in tokens: the test's mean over its baseline runs, less the part replay-first answers from
        the recording (``prefix``), which costs nothing. At least 1, as scores divide by it."""
        return max(1.0, self.history.cost(t) - self.prefix.get(t, 0.0))

    def runnable(self, t: str) -> bool:
        """Whether running ``t`` can tell anything about the change. Three conditions:

        - it passes on the original app, in at least half its baseline runs (rule 1: if it already fails there,
          its failure on the changed copy says nothing about the change);
        - the replay has not already given its outcome on the changed copy (``replayed``);
        - the recording has a valid run of it on this copy (``missing``)."""
        return t not in self.replayed and t not in self.missing and self.history.baseline_pass_rate(t) >= 0.5


@dataclass
class ExecutionLog:
    """What a strategy did on one changed copy: the tests it ran, in order, with outcome and cost, and why it
    stopped. The adaptive method also records P(broken), its probability that the change broke something, and
    which changed component it blames."""

    strategy: str
    steps: list[tuple[str, bool, float]] = field(default_factory=list)  # (test_id, passed, cost)
    # Why the run ended:
    # - regression: a test failed (rule 2 ends the run there)
    # - exhausted: every test it could run ran and passed
    # - budget: the budget kept a test out, so the run has no verdict
    # - the adaptive method's own: clean (P(broken) fell below its threshold), uninformative (no test left could
    #   change P(broken)), no_components (the change has no component to reason about)
    stop_reason: str = "budget"
    p_broken: float | None = None  # the adaptive method's final P(broken)
    # P(broken) just before each test the adaptive method ran, in order: what its clean stop compares with the
    # threshold, and what a threshold is set on (``experiment/stopping.py``)
    trace: list[float] = field(default_factory=list)
    # the adaptive method's final probability that each changed component is broken, most likely first: for a
    # batch of changes, which of them the outcomes point at
    blame: list[tuple[str, float]] = field(default_factory=list)
    # what ``traceeval check`` found when it isolated the edits behind a failure (``experiment/isolation.py``);
    # its runs are not in ``steps`` and its tokens not in ``cost``
    isolation: dict | None = None

    @property
    def cost(self) -> float:
        """Tokens spent on the tests run."""
        return sum(c for _, _, c in self.steps)

    @property
    def executed(self) -> list[str]:
        """The tests run, in order."""
        return [t for t, _, _ in self.steps]


# ---------------------------------------------------------------------------- dependency matching
# Which tests a change touches. A test's dependencies are the components its runs were sent or ran, named as in a
# change set. ``matches`` is the one place that decides whether a changed component touches them; first, its
# helper for code changed at a module's top level.
def _module_prefix(cid: str) -> str | None:
    """For code changed at a module's top level (``code:<file>``), the prefix of the dependencies it touches;
    None for any other component. Top-level code (imports, constants, registrations) runs at import, before any
    test, so no test records its lines: the change touches the tests that ran a function of the file. A package's
    ``__init__.py`` runs before every module of the package (it imports the tool modules, and so registers them):
    a change there touches the tests that ran any code under the package."""
    if not cid.startswith("code:") or "::" in cid or "#" in cid:
        return None
    if cid.removeprefix("code:").rsplit("/", 1)[-1] == "__init__.py":
        return cid[: -len("__init__.py")]  # code:tools/__init__.py -> code:tools/
    return cid + "::"


def matches(component: ChangedComponent, deps: set[str]) -> bool:
    """Does a changed component touch a test whose dependencies (declared or observed) are ``deps``? It does in
    one of three ways:

    - the component is one of them: ``tool:x#schema`` for a test in which an agent was offered tool x, ``tool:x``
      for one that called it, and likewise a function, a line, a setting or the starting data;
    - its base is (``ChangedComponent.base``): tests record a skill or an agent whole (``skill:x``, ``agent:x``),
      so a change to ``skill:x#procedure`` or ``agent:x.tools`` touches every test that used skill x or ran
      agent x;
    - it is code at a module's top level, and the test ran code of that file or package (``_module_prefix``)."""
    cid, base = component.id, component.base
    if cid in deps or base in deps:
        return True
    prefix = _module_prefix(cid)
    return prefix is not None and any(d.startswith(prefix) for d in deps)


def affinity(change: ChangeSet, deps: set[str]) -> int:
    """How many changed components touch a test whose dependencies are ``deps``: how close the test is to the
    change. Changed lines count once per file, so a long hunk does not outweigh a changed skill or setting."""
    n, line_files = 0, set()
    for c in change.components:
        if not matches(c, deps):
            continue
        if c.kind == "line":
            line_files.add(c.file)
        else:
            n += 1
    return n + len(line_files)


def line_hit(change: ChangeSet, deps: set[str]) -> bool:
    """Did the test execute at least one changed line (finest-grained evidence of impact)?"""
    return any(c.kind == "line" and c.id in deps for c in change.components)


def weighted_affinity(change: ChangeSet, dep_freq: dict[str, float]) -> float:
    """``affinity``, each match weighted by how often the test's baseline runs used the dependency it matched
    (``dep_freq``: dependency -> the share of those runs)."""
    total = 0.0
    deps = set(dep_freq)
    line_files: dict[str, float] = {}
    for c in change.components:
        if not matches(c, deps):
            continue
        # a changed line counts once per file, at the frequency of the most-run of that file's changed lines
        if c.kind == "line":
            line_files[c.file] = max(line_files.get(c.file, 0.0), dep_freq.get(c.id, 1.0))
            continue
        # the frequency of the dependency that made it match, in any of the three ways of ``matches``; the
        # highest if several did
        prefix = _module_prefix(c.id)
        total += max(dep_freq[d] for d in deps if d in (c.id, c.base) or (prefix and d.startswith(prefix)))
    return total + sum(line_files.values())


class Strategy:
    """A test-selection strategy. Most implement ``order`` and keep the default ``run``; an adaptive one overrides
    ``run`` as well, and keeps its two rules."""

    name = "base"
    stochastic = False  # True when ``order`` uses ctx.rng: the order is then cached per seed as well as per change

    def order(self, ctx: SelectionContext) -> list[str]:
        """The test ids for this change, most promising first; the default ``run`` walks them within the budget."""
        raise NotImplementedError

    def cached_order(self, ctx: SelectionContext) -> list[str]:
        """``order``, computed once per change (and per seed, for a stochastic strategy) when the caller passes a
        cache in ``ctx.options["order_cache"]``. An order does not depend on the budget, so the evaluator's runs
        at several budgets share it."""
        cache = ctx.options.get("order_cache")
        if cache is None:
            return self.order(ctx)
        # the seed is in the key only for a stochastic order: any other is the same for every seed
        key = (self.name, ctx.change.variant, ctx.options.get("seed") if self.stochastic else None)
        if key not in cache:
            cache[key] = self.order(ctx)
        return list(cache[key])

    def run(self, ctx: SelectionContext, oracle: Oracle) -> ExecutionLog:
        """The default run: the order, walked within the budget under the two rules of the module docstring. A
        test that does not fit in what is left of the budget is skipped; the run goes on with the next one."""
        log = ExecutionLog(self.name)
        # rule 1, through ``ctx.runnable``: a test that fails on the original app is left out of the order, as are
        # the tests the replay settled and those with no valid run
        order = [t for t in self.cached_order(ctx) if ctx.runnable(t)]
        remaining, kept_out = ctx.budget, False  # kept_out: the budget, not the end of the order, left a test unrun
        for i, t in enumerate(order):
            if ctx.cost(t) > remaining:
                kept_out = True
                continue
            passed, cost = oracle(t)
            log.steps.append((t, passed, cost))
            remaining -= cost
            # rule 2: the first failure ends the run
            if not passed:
                log.stop_reason = "regression"
                return log
            if remaining <= 0:  # the budget is spent: tests further down the order stay unrun
                kept_out = kept_out or i < len(order) - 1
                break
        # no test failed: either the whole order ran, or the budget cut it short and the run has no verdict
        log.stop_reason = "budget" if kept_out else "exhausted"
        return log
