"""Run one test on a changed copy of the app behind the recording's cassette, metering the model's tokens, and
confirm an outcome by running the test again.

``traceeval check`` and its ``--isolate`` (isolation.py) share this runner. The cassette answers every request it
holds, for no tokens, and is never added to; the model answers the rest. A limit on tokens or calls is checked
before each request to the model, so the request in flight can take the tokens past it; the call limit also stops
a change that keeps asking the model forever. Neither a limit nor an invalid run (INFRA_INVALID) is evidence of a
regression: the test then has no outcome.
"""

import math
import os
from dataclasses import dataclass, field
from types import SimpleNamespace

from traceeval.llm.chat import new_client

from .executor import run_case
from .replay_first import cassette_client, in_front


class RunLimit(RuntimeError):
    """A run stopped by the runner, not a failure of the app: a token or call limit was reached, or the tokens
    spent could not be saved (``MeteredClient.persist``)."""


class MeteredClient:
    """The model behind the cassette (``ReplayFirstClient.live``). It counts the tokens of its answers, and
    refuses a request (``RunLimit``) once ``budget``, a number of tokens over all runs, or ``max_calls``, the
    calls of one run, is reached. The model's own client is opened at the first request."""

    def __init__(self, backend, budget=float("inf"), max_calls=128, on_usage=None):
        self.backend, self.budget, self.max_calls = backend, budget, max_calls
        self.on_usage = on_usage  # told the tokens spent before each request and after its answer (``persist``)
        self.inner = None  # the model's client, opened at the first request
        self.tokens = 0.0  # the tokens of every answer, over all runs
        self.calls = 0  # model calls, over all runs
        self.run_calls = 0  # model calls of the run in progress: the runner sets it to 0 before each run
        self.stopped = None  # the limit that stopped the run in progress: "budget", "call_limit" or "checkpoint_io"
        self.pending_request = False  # a request is with the model and not answered yet
        # the shape of an OpenAI client, as the agents call it: client.chat.completions.create(...)
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **request):
        """One model call, unless a limit is reached: then ``RunLimit``, and the run gets no further answer."""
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
        """Tell ``on_usage`` the tokens spent so far, with ``pending`` true while a request is with the model.
        refresh.py saves them as they come (``refresh._attempt``): a refresh stopped midway still knows what it
        spent, and a request cut off is not counted as free."""
        if self.on_usage:
            try:
                self.on_usage(self.tokens, pending)
            except OSError as exc:
                # run_case records an exception raised through a model call as HARNESS_ERROR. ``stopped`` marks
                # the run as stopped by the runner, so that this record is never taken for an outcome of the app.
                self.stopped = "checkpoint_io"
                raise RunLimit("checkpoint_io") from exc


@dataclass
class Observation:
    """One run of a test: its record, its tokens (``cost``), whether it replayed to the end with no model call,
    and, for a run with no outcome, why (``unresolved``: the limit that stopped it, or "infrastructure")."""

    record: dict
    cost: float
    replayed: bool
    unresolved: str | None = None


@dataclass
class Confirmation:
    """The answer of ``confirm_case`` about a test's outcome: True or False, or None when a run gave no outcome
    (``reason`` says why); with every run made to decide it, each paid for."""

    matched: bool | None
    observations: list[Observation] = field(default_factory=list)
    reason: str | None = None

    @property
    def cost(self):
        """The tokens of every run made."""
        return sum(o.cost for o in self.observations)


def confirm_case(run, predicate, confirm=False, confirm_passes=False):
    """Answer ``predicate`` (did the test fail? did it reproduce the failure?) from at most three runs of a test;
    ``run(again)`` makes one.

    Without ``confirm`` the first run answers. With it, the answer takes two runs that agree: a first run for which
    the predicate holds is run again, and a third run breaks a tie. A first run for which it does not hold is run
    again only with ``confirm_passes``: the check takes a pass at its word, whereas isolation needs a subset that
    does not reproduce the failure confirmed, since that proves a combination minimal. A run that replayed to the
    end is not repeated: it made no model call, and under condition D the app runs the same way on the same answers.
    A run with no outcome ends the question with None.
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
    """Runs tests one at a time on changed copies of the app, behind the recording's cassette and with the metered
    model behind that (``MeteredClient``: ``budget`` tokens over all runs, ``max_calls`` per run). Each run starts
    from fresh app state (``run_case``)."""

    def __init__(self, history_dir, backend, budget=float("inf"), max_calls=128, verbose=False):
        # with a token budget every model call must be metered: a judge on another model would go around the meter
        judge = os.environ.get("TRACEEVAL_JUDGE")
        if math.isfinite(budget) and judge and judge != ("qwen" if backend == "llm" else "gemma"):
            raise ValueError("bounded diagnosis requires the judge to use the same model as the agents")
        self.backend, self.verbose = backend, verbose
        self.client = cassette_client(history_dir, backend)
        self.meter = MeteredClient(backend, budget, max_calls)
        self.client.live = self.meter
        self.seconds = 0.0  # the time of every run, for the check's report
        self.events = []  # one entry per attempt: the evidence an isolation keeps (``isolation.Probe``)

    def once(self, sut, case, variant, again=False):
        """One run of ``case`` on ``sut``, made again once if it is invalid (INFRA_INVALID) and no limit stopped
        it; ``again`` marks a confirmation run. Returns its ``Observation``, with the tokens of both attempts."""
        start_cost = self.meter.tokens
        for attempt in range(2):
            # a new run: the cassette's counts and the run's calls and stop start over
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
