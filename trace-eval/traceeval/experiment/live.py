"""Run and confirm one case behind a read-only cassette, accounting for every model request.

Checking and batch diagnosis share this runner. Limits stop before the next live request; the request already
in flight can exceed the token allowance. A call limit also bounds changes that keep asking the model forever.
Neither a limit nor an infrastructure failure is evidence of a regression.
"""

import math
import os
from dataclasses import dataclass, field
from types import SimpleNamespace

from traceeval.llm.chat import new_client

from .executor import run_case
from .replay_first import cassette_client, in_front


class RunLimit(RuntimeError):
    """The runner's allowance was exhausted, not an application failure."""


class MeteredClient:
    """Lazily open the live client, meter its answers, and enforce limits between requests."""

    def __init__(self, backend, budget=float("inf"), max_calls=128, on_usage=None):
        self.backend, self.budget, self.max_calls = backend, budget, max_calls
        self.on_usage = on_usage
        self.inner = None
        self.tokens = 0.0
        self.calls = 0
        self.run_calls = 0
        self.stopped = None
        self.pending_request = False
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **request):
        if self.tokens >= self.budget:
            self.stopped = "budget"
        elif self.run_calls >= self.max_calls:
            self.stopped = "call_limit"
        if self.stopped:
            raise RunLimit(self.stopped)
        if self.inner is None:
            self.inner = new_client(self.backend, use_cache=self.backend == "replay")
        self.calls += 1
        self.run_calls += 1
        self.persist(True)
        self.pending_request = True
        answer = self.inner.chat.completions.create(**request)
        self.tokens += answer.usage.prompt_tokens + answer.usage.completion_tokens
        self.pending_request = False
        self.persist(False)
        return answer

    def persist(self, pending):
        if self.on_usage:
            try:
                self.on_usage(self.tokens, pending)
            except OSError as exc:
                # run_case catches exceptions raised through an LLM call. Preserve this external failure so
                # its HARNESS_ERROR record can never be mistaken for an application outcome.
                self.stopped = "checkpoint_io"
                raise RunLimit("checkpoint_io") from exc


@dataclass
class Observation:
    """One case's valid outcome, or an explicit reason it could not be established."""

    record: dict
    cost: float
    replayed: bool
    unresolved: str | None = None


@dataclass
class Confirmation:
    """A predicate confirmed on a case, plus all runs paid for to decide it."""

    matched: bool | None
    observations: list[Observation] = field(default_factory=list)
    reason: str | None = None

    @property
    def cost(self):
        return sum(o.cost for o in self.observations)


def confirm_case(run, predicate, confirm=False, confirm_passes=False):
    """Confirm a predicate by two agreeing votes out of at most three valid runs.

    Ordinary checks only repeat failures. Diagnosis can also confirm non-reproduction, since a passing subset
    is used to establish minimality. A completely replayed outcome is deterministic and needs no repetition.
    """
    observations, votes = [], []
    for i in range(3):
        observation = run(i > 0)
        observations.append(observation)
        if observation.unresolved:
            return Confirmation(None, observations, observation.unresolved)
        matched = bool(predicate(observation.record))
        votes.append(matched)
        if observation.replayed or not confirm or (i == 0 and not matched and not confirm_passes):
            return Confirmation(matched, observations)
        if votes.count(matched) == 2:
            return Confirmation(matched, observations)
    raise AssertionError("three binary votes must have a majority")


class CaseRunner:
    """A sequential runner for one history and backend; each case starts with fresh application state."""

    def __init__(self, history_dir, backend, budget=float("inf"), max_calls=128, verbose=False):
        judge = os.environ.get("TRACEEVAL_JUDGE")
        if math.isfinite(budget) and judge and judge != ("qwen" if backend == "llm" else "gemma"):
            raise ValueError("bounded diagnosis requires the judge to use the same model as the agents")
        self.backend, self.verbose = backend, verbose
        self.client = cassette_client(history_dir, backend)
        self.meter = MeteredClient(backend, budget, max_calls)
        self.client.live = self.meter
        self.seconds = 0.0
        self.events = []

    def once(self, sut, case, variant, again=False):
        start_cost = self.meter.tokens
        for attempt in range(2):
            self.client.begin()
            self.meter.run_calls, self.meter.stopped = 0, None
            cost, calls = self.meter.tokens, self.meter.calls
            with in_front(self.backend, self.client):
                rec = run_case(sut, case, backend=self.backend, variant=variant)
            self.seconds += rec["latency_ms"] / 1000
            self.events.append(
                {
                    "variant": variant,
                    "test": case.id,
                    "again": again,
                    "attempt": attempt,
                    "passed": rec["passed"],
                    "classification": rec["classification"],
                    "failed_checks": rec["failed_checks"],
                    "error": rec.get("error"),
                    "tokens": self.meter.tokens - cost,
                    "calls": self.meter.calls - calls,
                    "seconds": rec["latency_ms"] / 1000,
                    "limit": self.meter.stopped,
                    "replayed": self.client.missed == 0,
                }
            )
            if self.meter.stopped or rec["classification"] != "INFRA_INVALID":
                break
        unresolved = self.meter.stopped
        if not unresolved and rec["classification"] == "INFRA_INVALID":
            unresolved = "infrastructure"
        spent = self.meter.tokens - start_cost
        if self.verbose:
            outcome = unresolved or ("pass" if rec["passed"] else f"FAIL {','.join(rec['failed_checks'])}")
            label = case.id + (" (again)" if again else "")
            print(f"  {label:22s} {outcome:40s} {spent:>7,.0f} tokens", flush=True)
        return Observation(rec, spent, self.client.missed == 0, unresolved)
