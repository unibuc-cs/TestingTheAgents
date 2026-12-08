"""Find which members of a failing batch make one of its tests fail: one member (a culprit) or several together
(a combination). Used by ``traceeval check --isolate``.

The failure to reproduce is the test's classification and failed checks (``failure_signature``). A subset of the
members is kept only if a live run of the test on it reproduces that failure. The suspects of the day's map
(culprits.py) are only tried first: a member that passes alone may still take part in a combination. A completed
result is minimal: removing any one of its members stops the failure. It need not be the smallest such subset,
nor the only explanation. A limit, or a run with no outcome, leaves the result unresolved.
"""

import hashlib
import json
import math
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from traceeval.mutation import materialize_variant
from traceeval.mutation.catalog import batch
from traceeval.mutation.operators import PatchError

from .live import CaseRunner, confirm_case
from .manifest import baseline_copy
from .sutloader import load_sut


def failure_signature(record):
    """What a failure is, for isolation: the run's classification and failed checks, and the last line of its
    error when no check failed. None for a run that passed or is invalid (INFRA_INVALID)."""
    if record.get("passed") or record.get("classification") == "INFRA_INVALID":
        return None
    checks = sorted(record.get("failed_checks") or [])
    # An exception with no failed assertion needs its error as well: two unrelated crashes must not match.
    error = (record.get("error") or "").strip().splitlines()
    return {
        "classification": record["classification"],
        "checks": checks,
        "error": error[-1] if not checks and error else None,
    }


@dataclass
class Probe:
    """One subset of the members tried: whether the test reproduced the failure on it (None: no outcome,
    ``reason`` says why), the tokens it took and the runner's events."""

    members: tuple[str, ...]
    reproduced: bool | None
    reason: str | None = None
    tokens: float = 0.0
    events: list[dict] = field(default_factory=list)


@dataclass
class Isolation:
    """What isolation found: ``status`` "culprit" (one member), "combination" (several) or "unresolved"
    (``reason`` says why); the members; whether they are ``minimal``; and every probe made, the evidence. The rest
    says what was isolated (``test``, ``batch``, ``target``) and under what limits."""

    status: str
    members: list[str]
    minimal: bool = False
    reason: str | None = None
    probes: list[Probe] = field(default_factory=list)
    target: dict | None = None
    test: str | None = None
    batch: str | None = None
    budget: float | None = None
    confirmed: bool = False
    max_calls: int = 128

    @property
    def tokens(self):
        """The tokens of every probe."""
        return sum(p.tokens for p in self.probes)

    def to_dict(self):
        return asdict(self) | {"tokens": self.tokens}


def reduce_batch(members, suspects, evaluate):
    """A minimal subset of ``members`` on which the failure reproduces; ``evaluate(subset)`` tries one subset and
    returns its ``Probe``.

    First the original app (no member) must not reproduce the failure, and the whole batch must. Then the
    ``suspects`` alone are tried, when they are fewer. Then a delta-debugging search (a variant of ddmin): the
    current subset is split into n parts, each part and each complement is tried, the first that reproduces the
    failure becomes the current subset, and the split gets finer when none does. Every candidate is tried: that one
    half does not reproduce the failure says nothing of the other. Last, no one-member removal may reproduce it,
    which makes the result minimal. Each subset is tried once per search.

    A limit or an invalid run (INFRA_INVALID) ends the search as unresolved, with the last subset that reproduced
    the failure. A subset that cannot be built counts as not reproducing it, except in the last step, where it
    leaves the result unresolved.
    """
    original = tuple(members)
    if not original or len(set(original)) != len(original):
        raise ValueError("isolation needs distinct batch members")
    probes, cache = [], {}

    def probe(part):
        # the members in the batch's order, so that the same subset is the same key
        part = tuple(m for m in original if m in part)
        if part not in cache:
            result = evaluate(part)
            cache[part] = result
            probes.append(result)
        return cache[part]

    def result(status, current, minimal=False, reason=None):
        return Isolation(status, list(current), minimal, reason, probes)

    # the original app must not reproduce the failure, and the whole batch must
    baseline = probe(())
    if baseline.reproduced is not False:
        return result("unresolved", original, reason=baseline.reason or "baseline_reproduces")
    full = probe(original)
    if full.reproduced is not True:
        return result("unresolved", original, reason=full.reason or "failure_not_reproduced")
    current = original
    # the suspects first (culprits.py): when they alone reproduce the failure, the search starts from them
    shortlist = tuple(m for m in original if m in suspects)
    if shortlist and shortlist != current:
        candidate = probe(shortlist)
        if candidate.reproduced:
            current = shortlist
        elif candidate.reason in ("budget", "call_limit", "infrastructure"):
            return result("unresolved", current, reason=candidate.reason)
    # delta debugging: the current subset in n parts; each part, then each complement, until one reproduces
    n = 2
    while len(current) > 1:
        size = math.ceil(len(current) / n)
        parts = [current[i : i + size] for i in range(0, len(current), size)]
        candidates = parts + [tuple(m for m in current if m not in part) for part in parts]
        reduced = False
        for candidate in candidates:
            if not candidate or candidate == current:
                continue
            answer = probe(candidate)
            if answer.reproduced:
                current, n, reduced = candidate, max(2, n - 1), True
                break
            if answer.reason in ("budget", "call_limit", "infrastructure"):
                return result("unresolved", current, reason=answer.reason)
        if reduced:
            continue
        if n >= len(current):  # the parts were single members: no finer split is left
            break
        n = min(len(current), n * 2)  # none reproduced the failure: split finer
    # Minimality needs a valid negative observation for every one-member deletion, including the empty set.
    deletions = [probe(tuple(m for m in current if m != member)) for member in current]
    if any(p.reproduced is not False for p in deletions):
        return result("unresolved", current, reason="minimality_unresolved")
    return result("culprit" if len(current) == 1 else "combination", current, minimal=True)


def isolate_failure(
    members,
    suspects,
    case,
    target,
    history_dir,
    backend,
    budget,
    *,
    confirm=True,
    max_calls=128,
    batch_id=None,
    verbose=False,
):
    """Find which ``members`` of a batch make ``case`` fail with ``target`` (``reduce_batch``). Each subset is
    applied to the recording's copy of the original app, and the test runs on it behind the recording's cassette
    (``live.CaseRunner``); with ``confirm`` each answer, a pass included, takes two agreeing runs
    (``live.confirm_case``).

    ``budget`` is in tokens of the model, checked before each request: the request in flight can take the tokens
    past it, and no request starts after that. A run that replays to the end costs nothing, so it still runs with a
    budget of zero.
    """
    if not math.isfinite(budget) or budget < 0 or max_calls < 1:
        raise ValueError("isolation needs a finite nonnegative budget and a positive call limit")
    if not target:
        raise ValueError("isolation needs a failure signature")
    runner = CaseRunner(history_dir, backend, budget, max_calls)
    original = baseline_copy(history_dir)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:

        def evaluate(part):
            """One subset tried: its members applied together to a fresh copy of the original app (none: the
            original app itself), and the test run on it until ``confirm_case`` says whether the failure
            reproduces."""
            # the subset's name: the same members give the same name
            key = hashlib.sha256(json.dumps(part).encode()).hexdigest()[:16]
            name = f"isolate_{key}"
            start = len(runner.events)
            before = runner.meter.tokens
            sut = None
            try:
                mutation = batch(name, "Failure isolation probe", list(part)) if part else None
                path, _ = materialize_variant(mutation, Path(temp), baseline=original)
                sut = load_sut(path)
                answer = confirm_case(
                    lambda again: runner.once(sut, case, name, again),
                    lambda rec: failure_signature(rec) == target,
                    confirm=confirm,
                    confirm_passes=True,
                )
                probe = Probe(part, answer.matched, answer.reason)
                # the original app must pass the test: a failure of another kind there leaves nothing to isolate
                if not part and answer.matched is False and any(not o.record["passed"] for o in answer.observations):
                    probe = Probe(part, None, "baseline_fails")
            # a subset that cannot be built or loaded (its members' edits clash, say) has no outcome
            except (PatchError, ImportError, SyntaxError, OSError) as exc:
                probe = Probe(part, None, f"invalid_subset: {type(exc).__name__}: {exc}")
            finally:
                if sut is not None:
                    sut.unload()
            probe.tokens = runner.meter.tokens - before
            probe.events = runner.events[start:]
            if verbose:
                outcome = "reproduced" if probe.reproduced else "not reproduced"
                print(
                    f"  isolate {', '.join(part) or '(baseline)'}: {probe.reason or outcome}, "
                    f"{probe.tokens:,.0f} tokens",
                    flush=True,
                )
            return probe

        result = reduce_batch(members, suspects, evaluate)
    result.target, result.test, result.batch, result.budget = target, case.id, batch_id, budget
    result.confirmed, result.max_calls = confirm, max_calls
    return result
