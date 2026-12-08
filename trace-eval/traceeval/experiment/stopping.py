"""Set the early clean-stop threshold so that at most alpha (say 10%) of regressions are wrongly called clean.

Only ``traceeval check --miss-rate alpha`` uses it: without that option a check never stops early with a clean
verdict. Terms, one name each:
- P(broken): the method's probability that the change broke something. It only falls while tests pass.
- a regression's value: P(broken) just before its first revealing test, the first test in the method's order
  that fails for it. A threshold above the value stops the check before that test: the regression is missed,
  unless a coverage rule runs the test anyway.
- learning changes (``learn``) teach the method; calibration changes (``calibration``) supply the values. The
  method's ``calibrate()`` is its learning step and has nothing to do with calibration changes.

Each group of changes (``group_of``) gets its own threshold: a low value among its calibration regressions
(``threshold``, split conformal prediction), or none when it has too few, and then every reached test runs. The
bound assumes the next regression is like the past ones of its group (exchangeable: shuffled together, nothing
tells it apart); a low P(broken) alone guarantees nothing. Values are cached in history/stop_values.json. A new
baseline generation needs its own learning and calibration evidence. Method: docs/RESEARCH_PLAN.md §3.4."""

import hashlib
import json
import math
import random
from pathlib import Path

from traceeval.mutation.generator import split
from traceeval.selection import SelectionContext, get_strategy
from traceeval.selection.adaptive_bayes import AdaptiveBayes

from .history import History
from .manifest import selection_digest
from .replay_first import Replays


def group_of(change_set) -> str:
    """The group of a change: what its diff edits, read off its components before any test runs. Each group has
    its own threshold.

    Text the model reads (a skill's prose, an agent's prompt, a tool's description) is a group of its own. The
    method's prior holds such edits unlikely to break anything (``adaptive_bayes.PRIOR``), so their values are
    the lowest: with one threshold for every group, nearly all the misses would fall on them. A change of several
    kinds goes to the first group that matches below."""
    kinds = {c.kind for c in change_set.components}
    if "skill" in kinds:
        return "a skill's steps"
    if kinds & {"skill-prose", "agent-prompt", "tool-schema"}:
        return "text the model reads"
    if "agent" in kinds:
        return "an agent's tools and skills"
    if "config" in kinds:
        return "the configuration"
    if "fixture" in kinds:
        return "the starting data"
    return "code"


def threshold(values: list[float], alpha: float, confidence: float | None = None) -> float:
    """Choose an early-stop threshold for target miss rate ``alpha``.

    ``values`` must be sorted in increasing order. With n calibration values, return the k-th smallest.
    A regression whose value is below it can be missed: the check may stop before its first revealing test.
    If k = 0, return minus infinity to disable early stopping.

    By default, k = floor(alpha * (n + 1)). If the next regression is exchangeable with the calibration
    regressions, its rank among all n + 1 values is equally likely to be any position. It can be missed only
    in the lowest k positions, so the miss probability is at most k / (n + 1) <= alpha. For alpha = 0.1,
    n = 19 gives k = 2; n = 8 gives k = 0. At least 9 values are needed to allow an early stop.

    This guarantee averages over possible calibration sets; a particular set can have a higher miss rate.
    Setting ``confidence=0.9`` instead asks that at least 90% of calibration sets give a miss rate of at
    most ``alpha``.

    For the confidence calculation, imagine the cutoff c that would miss exactly an alpha fraction of all
    regressions; nobody knows it. The k-th calibration value is at or below c, and so misses at most alpha, if at
    least k of the n values are below c. Each value is below c with probability alpha, independently of the
    others, so that count is binomial. Choose the largest k for which the probability of at least k values below c
    is at least ``confidence``."""
    n = len(values)
    if confidence is None:
        k = math.floor(alpha * (n + 1))
    else:
        k, tail = 0, 1.0  # tail = P(at least k of the n values are below c), 1 for k = 0
        while k < n:
            tail -= math.comb(n, k) * alpha**k * (1 - alpha) ** (n - k)  # now P(at least k + 1 of them are)
            if tail < confidence:
                break
            k += 1
    return values[k - 1] if k >= 1 else -math.inf


class LearnsOnce(AdaptiveBayes):
    """``AdaptiveBayes`` that runs its learning step once per set of learning changes, then reuses the result.

    The learning step (``calibrate()``, the method's name for it) depends only on the learning changes, the same
    for every calibration change scored against them. Used by ``scripts/analysis/stop_with_guarantee.py``;
    ``stop_values`` does the same for any strategy."""

    def __init__(self, **settings):
        super().__init__(**settings)
        self._learnt = (None, None)  # (the learning changes, what the learning step returned for them)

    def calibrate(self, ctx):
        if self._learnt[0] != ctx.train_variants:
            self._learnt = (list(ctx.train_variants), super().calibrate(ctx))
        return self._learnt[1]


def calibration_split(history, allowed):
    """The changes a check may use, in two fixed halves (``generator.split``): learning changes and calibration
    changes. A learning change that shares an edit with a calibration change (the same catalog change, alone or
    in a batch) is dropped: the method must not have learnt from a regression whose value it then gives."""
    learn, calibration = split(allowed)
    permitted = set(learn)
    for variant in calibration:
        permitted.intersection_update(history.training_variants(variant))
    return [v for v in learn if v in permitted], calibration


def stop_values(
    history: History,
    replays: Replays,
    catalog: dict,
    learn: list[str],
    calibration: list[str],
    strategy: str = "adaptive_bayes",
) -> dict:
    """Per group, in increasing order, the values of the regressions among ``calibration``, with the method
    ``strategy`` learning from ``learn``. A regression's value is P(broken) just before its first revealing
    test, in the order the method runs the tests while each one passes (``trajectory``)."""
    method = type(get_strategy(strategy))()
    # The learning step depends only on ``learn``, the same for every change below: run it once, as
    # ``LearnsOnce`` does, but for any strategy.
    learn_step, learnt = method.calibrate, {}

    def learn_once(ctx):
        key = tuple(ctx.train_variants)
        if key not in learnt:
            learnt[key] = learn_step(ctx)
        return learnt[key]

    method.calibrate = learn_once
    passes = {t: history.baseline_pass_rate(t) >= 0.5 for t in history.baseline}  # on the original app
    values: dict[str, list[float]] = {}
    for v in calibration:
        if v not in replays.rows:  # not replayed: nothing to score
            continue
        revealing, missing = history.revealing_tests(v), history.missing(v)
        # Caught by the replay alone: the check ends before any test runs, so no threshold has a say.
        if any(passes[t] for t in replays.new_failures(v)):
            continue
        # a guard: the method must not have learnt from this change, nor from anything sharing an edit with it
        if not set(learn) <= set(history.training_variants(v)):
            raise ValueError("calibration training must exclude each change and overlapping batch members")
        # What a live check of this change would know: the tests the replay settled, the cost of each diverged
        # test after its replayed part, the tests with no valid run. No budget limit.
        ctx = SelectionContext(
            history.changesets[v],
            catalog,
            history,
            float("inf"),
            random.Random(0),
            train_variants=learn,
            replayed=replays.replayed(v),
            prefix=replays.prefix(v),
            missing=missing,
        )
        # The value. None when no test the method can run reveals the change, or when the change has no
        # component to reason about: no threshold changes the outcome of such a change.
        value = next((p for t, p in method.trajectory(ctx) if t in revealing), None)
        if value is not None:
            values.setdefault(group_of(history.changesets[v]), []).append(value)
    return {group: sorted(vs) for group, vs in values.items()}


def clean_threshold(
    history_dir: Path,
    history: History,
    catalog: dict,
    change_set,
    alpha: float,
    allowed: list[str],
    strategy: str = "adaptive_bayes",
) -> tuple[float, list[str], str]:
    """What ``traceeval check --miss-rate alpha`` stops by, for ``change_set``. Returns:

    - the threshold of the change's group (minus infinity: no early stop);
    - the learning changes: the check's method must learn from exactly these, so that its P(broken) is on the
      scale the threshold was set on;
    - a sentence, printed by the check, that says what the threshold rests on.

    ``allowed`` are the recorded changes the check may use: all but the change under test and those that share
    an edit with it."""
    from .generations import fresh_learning, resolve_history
    from .manifest import load_manifest

    history_dir = resolve_history(history_dir)
    # After a baseline refresh, past values describe the old app: no early stop until the new generation has its
    # own learning and calibration evidence.
    if not fresh_learning(load_manifest(history_dir)):
        return -math.inf, [], "new baseline: historical thresholds are stale; run every reached test"
    replays = Replays.load(history_dir)
    if replays is None:
        raise SystemExit(f"{history_dir} has not been replayed: run traceeval replay-first --workdir {history_dir}")
    learn, calibration = calibration_split(history, allowed)
    # A cache. The values depend on the recording, the two halves, the strategy code and this file (it holds the
    # groups; any edit here, comments included, recomputes them). They are read back while all of these match,
    # and saved only when ``allowed`` is every recorded change, as for a change from outside the recording;
    # otherwise the halves are a one-off.
    path = Path(history_dir) / "history" / "stop_values.json"
    this_file = hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16]
    # the recording's fingerprint: each run's outcome, cost and dependencies, the change sets and the replays
    evidence = hashlib.sha256()
    for name, stats in [
        ("baseline", history.baseline),
        ("unchanged", history.unchanged),
        *sorted(history.variants.items()),
    ]:
        evidence.update(name.encode())
        for test, observed in sorted(stats.items()):
            evidence.update(test.encode())
            for record in observed.runs:
                evidence.update(
                    json.dumps(
                        {k: record.get(k) for k in ("passed", "classification", "tokens", "deps")}, sort_keys=True
                    ).encode()
                )
    evidence.update(
        json.dumps({name: cs.to_dict() for name, cs in sorted(history.changesets.items())}, sort_keys=True).encode()
    )
    evidence.update(json.dumps(replays.rows, sort_keys=True).encode())
    stamp = {
        "strategy": strategy,
        "selection": selection_digest(),
        "stopping": this_file,
        "learn": learn,
        "calibration": calibration,
        "evidence": evidence.hexdigest(),
    }
    kept = json.loads(path.read_text()) if path.exists() else {}
    if all(kept.get(k) == v for k, v in stamp.items()):
        values = kept["values"]
    else:
        values = stop_values(history, replays, catalog, learn, calibration, strategy)
        if set(allowed) == set(history.variants):
            path.write_text(json.dumps({**stamp, "values": values}))
    group = group_of(change_set)
    group_values = values.get(group, [])
    tau = threshold(group_values, alpha)
    if tau == -math.inf:
        need = math.ceil(1 / alpha) - 1  # the fewest values with floor(alpha (n + 1)) >= 1: 9 at alpha = 0.1
        basis = (
            f"no threshold for a miss rate of {alpha:.0%}: {len(group_values)} recorded regressions are changes to "
            f"{group}, and {need} are needed; a clean verdict takes every test the change reaches"
        )
    else:
        # three significant digits: the threshold can be close to zero (a past regression the method was confident
        # was clean), and two decimals would show 0.00
        basis = (
            f"clean when P(something broke) is under {tau:.3g}: set on {len(group_values)} recorded regressions "
            f"that are changes to {group}, for a miss rate of at most {alpha:.0%}"
        )
    return tau, learn, basis
