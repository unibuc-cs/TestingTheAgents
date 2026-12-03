"""Reduce a batch to one change or a combination that reproduces a specific failed assertion.

The replay's suspects only prioritize probes: a member that passes alone may participate in an interaction.
Every retained subset must actually reproduce the target. Completed results are one-removal minimal, not
necessarily the smallest possible or the only explanation. Limits and invalid subsets leave an unresolved result.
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
    """The failed assertions and classification to reproduce, excluding invalid observations."""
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
    """One subset evaluated against the same target; None means no valid decision."""

    members: tuple[str, ...]
    reproduced: bool | None
    reason: str | None = None
    tokens: float = 0.0
    events: list[dict] = field(default_factory=list)


@dataclass
class Isolation:
    """The search result and the evidence needed to inspect it."""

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
        return sum(p.tokens for p in self.probes)

    def to_dict(self):
        return asdict(self) | {"tokens": self.tokens}


def reduce_batch(members, suspects, evaluate):
    """Probe the baseline and full batch, then subsets and complements until no single removal still fails.

    ``evaluate`` returns a Probe. Results are memoized for this search only. A stop cannot discard the last
    confirmed reproducer. Testing both halves avoids inferring that a passing half makes the other one fail.
    """
    original = tuple(members)
    if not original or len(set(original)) != len(original):
        raise ValueError("isolation needs distinct batch members")
    probes, cache = [], {}

    def probe(part):
        part = tuple(m for m in original if m in part)
        if part not in cache:
            result = evaluate(part)
            cache[part] = result
            probes.append(result)
        return cache[part]

    def result(status, current, minimal=False, reason=None):
        return Isolation(status, list(current), minimal, reason, probes)

    baseline = probe(())
    if baseline.reproduced is not False:
        return result("unresolved", original, reason=baseline.reason or "baseline_reproduces")
    full = probe(original)
    if full.reproduced is not True:
        return result("unresolved", original, reason=full.reason or "failure_not_reproduced")
    current = original
    shortlist = tuple(m for m in original if m in suspects)
    if shortlist and shortlist != current:
        candidate = probe(shortlist)
        if candidate.reproduced:
            current = shortlist
        elif candidate.reason in ("budget", "call_limit", "infrastructure"):
            return result("unresolved", current, reason=candidate.reason)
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
        if n >= len(current):
            break
        n = min(len(current), n * 2)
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
    """Diagnose one failing test on catalog members, from the recording's immutable baseline copy.

    The allowance is in live tokens. It is checked before each request, so an in-flight request may overrun it.
    No new request is started after that. Replays still work with a zero allowance.
    """
    if not math.isfinite(budget) or budget < 0 or max_calls < 1:
        raise ValueError("isolation needs a finite nonnegative budget and a positive call limit")
    if not target:
        raise ValueError("isolation needs a failure signature")
    runner = CaseRunner(history_dir, backend, budget, max_calls)
    original = baseline_copy(history_dir)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:

        def evaluate(part):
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
                if not part and answer.matched is False and any(not o.record["passed"] for o in answer.observations):
                    probe = Probe(part, None, "baseline_fails")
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
