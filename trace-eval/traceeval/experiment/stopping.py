"""Calibrate an early clean-stop threshold from recorded regressions, separately for each change group.

Split earlier changes into training and calibration sets. For each calibration regression, record the
method's risk just before its first revealing test. The floor(alpha * (n + 1))-th smallest value supplies
the threshold; too few values disable early stopping. The miss-rate bound requires exchangeability
within the group, not merely a low predicted risk.

Cache values in history/stop_values.json, keyed by the evidence, method code and split.
New baseline generations need compatible training and calibration evidence."""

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
    """The group of a change, read off the kinds of its changed components before any test runs: what the change
    edits, as the method tells kinds of evidence apart (``adaptive_bayes.PRIOR``). Text the model reads (a
    skill's prose, an agent's prompt, a tool's description) is a group of its own: the method holds such an edit
    unlikely to break anything, so a threshold shared with a skill's steps would wave every such edit through. A
    change that touches several kinds is put with the first of the list below."""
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
    """The threshold for a miss rate of at most ``alpha``, from the values of n recorded regressions in
    increasing order: the k-th smallest, so that k - 1 of the n fall under it; minus infinity when k = 0 (no
    threshold is safe: every test runs).

    Without ``confidence``, k = floor(alpha (n + 1)): the miss rate is at most alpha on average over the sets of
    regressions the threshold could have been set on (split conformal prediction). With ``confidence``, the
    largest k for which the miss rate is at most alpha for that share of such sets: the miss rate of the k-th
    smallest value is the k-th smallest of n uniform draws, which is at most alpha exactly when at least k of the
    n draws are, a binomial tail."""
    n = len(values)
    if confidence is None:
        k = math.floor(alpha * (n + 1))
    else:
        k, tail = 0, 1.0  # tail = P(at least k of n draws are at most alpha)
        while k < n:
            tail -= math.comb(n, k) * alpha**k * (1 - alpha) ** (n - k)  # ... at least k + 1 of them
            if tail < confidence:
                break
            k += 1
    return values[k - 1] if k >= 1 else -math.inf


class LearnsOnce(AdaptiveBayes):
    """The adaptive method with what it learns from the other changes worked out once per set of them: it does not
    depend on the change under evaluation, and the changes a threshold is set on all learn from the same set."""

    def __init__(self, **settings):
        super().__init__(**settings)
        self._learnt = (None, None)  # the changes learnt from, and what ``calibrate`` returned for them

    def calibrate(self, ctx):
        if self._learnt[0] != ctx.train_variants:
            self._learnt = (list(ctx.train_variants), super().calibrate(ctx))
        return self._learnt[1]


def calibration_split(history, allowed):
    """Keep one fixed training set disjoint from every calibration change and its batch members."""
    learn, calibrate = split(allowed)
    permitted = set(learn)
    for variant in calibrate:
        permitted.intersection_update(history.training_variants(variant))
    return [v for v in learn if v in permitted], calibrate


def stop_values(
    history: History,
    replays: Replays,
    catalog: dict,
    learn: list[str],
    calibrate: list[str],
    strategy: str = "adaptive_bayes",
) -> dict:
    """Per group of changes, in increasing order: the value of every regression among ``calibrate`` that the
    replay leaves open, with the method learning from ``learn``."""
    method = type(get_strategy(strategy))()
    fit, fitted = method.calibrate, {}

    def cached_calibration(ctx):
        key = tuple(ctx.train_variants)
        if key not in fitted:
            fitted[key] = fit(ctx)
        return fitted[key]

    method.calibrate = cached_calibration
    passes = {t: history.baseline_pass_rate(t) >= 0.5 for t in history.baseline}
    values: dict[str, list[float]] = {}
    for v in calibrate:
        if v not in replays.rows:
            continue
        revealing, missing = history.revealing_tests(v), history.missing(v)
        # A replayed test that fails settles the change before any test runs: no threshold has a say there.
        if any(passes[t] for t in replays.new_failures(v)):
            continue
        if not set(learn) <= set(history.training_variants(v)):
            raise ValueError("calibration training must exclude each change and overlapping batch members")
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
        # the probability the method has reached when the first revealing test comes up; a change that no test
        # it can run reveals, or that leaves it no component to reason about, has no value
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
    """For a check of ``change_set`` against a recording: the threshold of its group for a miss rate of at most
    ``alpha``, the changes the method is to learn from (the half the values were not taken from, so that its
    probabilities are those the threshold was set on), and a sentence that says what the threshold rests on.
    ``allowed`` are the recorded changes the check may use: all of them but the change itself and its members."""
    from .generations import fresh_learning, resolve_history
    from .manifest import load_manifest

    history_dir = resolve_history(history_dir)
    if not fresh_learning(load_manifest(history_dir)):
        return -math.inf, [], "new baseline: historical thresholds are stale; run every reached test"
    replays = Replays.load(history_dir)
    if replays is None:
        raise SystemExit(f"{history_dir} has not been replayed: run traceeval replay-first --workdir {history_dir}")
    learn, calibrate = calibration_split(history, allowed)
    # The values depend on the recording, on the two halves, on the strategies' code and on this module (the
    # groups). They are kept when the check uses every recorded change (a change of its own is under test), and
    # read back while all four hold.
    path = Path(history_dir) / "history" / "stop_values.json"
    here = hashlib.sha256(Path(__file__).read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16]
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
        "stopping": here,
        "learn": learn,
        "calibrate": calibrate,
        "evidence": evidence.hexdigest(),
    }
    kept = json.loads(path.read_text()) if path.exists() else {}
    if all(kept.get(k) == v for k, v in stamp.items()):
        values = kept["values"]
    else:
        values = stop_values(history, replays, catalog, learn, calibrate, strategy)
        if set(allowed) == set(history.variants):
            path.write_text(json.dumps({**stamp, "values": values}))
    group = group_of(change_set)
    mine = values.get(group, [])
    tau = threshold(mine, alpha)
    if tau == -math.inf:
        need = math.ceil(1 / alpha) - 1  # the fewest values for which k = floor(alpha (n + 1)) is at least 1
        basis = (
            f"no threshold for a miss rate of {alpha:.0%}: {len(mine)} recorded regressions are changes to {group}, "
            f"and {need} are needed; a clean verdict takes every test the change reaches"
        )
    else:
        # three significant digits: where the method was sure of itself and wrong, the threshold is next to zero
        basis = (
            f"clean when P(something broke) is under {tau:.3g}: set on {len(mine)} recorded regressions that are "
            f"changes to {group}, for a miss rate of at most {alpha:.0%}"
        )
    return tau, learn, basis
