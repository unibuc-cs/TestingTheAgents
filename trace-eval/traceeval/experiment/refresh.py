"""Refresh the baseline: record a new generation of the accepted app in a store, and make it the store's active
baseline only if no test newly fails and a fresh audit agrees with its cassette. The parent recording is left as
it is, and no change recorded on it, nor any stop threshold, carries over. Each step saves its results as it goes,
so a stopped refresh resumes where it stopped. The steps: ``_refresh_cases``; their use: docs/USER_GUIDE.md §9."""

import hashlib
import math
import os
import platform
import random
import re
import shutil
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from traceeval.catalog import CATALOG_ROOT, load_catalog
from traceeval.llm.cache import Compare, ReplayFirstClient, Tee
from traceeval.llm.chat import model_name
from traceeval.tracing.codecov import CoverageSession

from .executor import attach_code_functions, run_case, write_jsonl
from .generations import atomic_json, atomic_replace, baseline_identity, pointer, read_json, resolve_history, store_lock
from .history import History
from .live import MeteredClient, RunLimit
from .manifest import _git, _servers, baseline_copy, catalog_digest, load_manifest, tree_digest
from .replay_first import cassette_path, in_front, recording_engine
from .sutloader import load_sut


def serving_identity(backend, serving_id):
    """The serving setup a generation is recorded and checked with: the backend, the model's name, the judge, what
    the servers say about themselves, and ``serving_id``, the operator's name for the weights and serving settings.
    The judge must be the agents' model, so that the audit sees every call."""
    judge = os.environ.get("TRACEEVAL_JUDGE") or ("qwen" if backend == "llm" else "gemma")
    if judge != ("qwen" if backend == "llm" else "gemma"):
        raise ValueError("refresh requires the judge to use the agents' model, so all calls can be audited")
    return {
        "backend": backend,
        "model": model_name(backend),
        "judge": judge,
        "id": serving_id,
        "servers": _servers(backend) if backend != "replay" else [],
    }


def outcome(record):
    """A run's outcome as the audit compares it: whether it passed, its classification and its failed checks. A
    changed outcome is counted apart from the model's answers that differ."""
    return (record["passed"], record["classification"], tuple(sorted(record["failed_checks"])))


class LimitedClient:
    """A limit on every call of a run, those the cassette answers included: a changed app can loop on answers the
    cassette holds without ever asking the model, which the meter alone would not stop."""

    def __init__(self, inner, model, max_calls):
        self.inner, self.model_id, self.max_calls = inner, model, max_calls
        self.calls, self.stopped = 0, False
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **request):
        if self.calls >= self.max_calls:
            self.stopped = True
            raise RunLimit("call_limit")
        self.calls += 1
        return self.inner.chat.completions.create(**request)


class ProbeRunner:
    """Runs one test at a time on the accepted app, with line coverage, keeping every answer it gets (``Tee``). A run
    goes behind a cassette, the model answering what the cassette lacks (nothing, with ``replay_only``), or, with
    ``fresh``, has the model answer every request, compared with the cassette. The model's client is opened once
    and kept; each run gets its own meter and limits."""

    def __init__(self, sut, backend, max_calls=128):
        self.sut, self.backend, self.max_calls = sut, backend, max_calls
        self._client = None

    def run(self, case, reference, *, fresh=False, replay_only=False, budget=math.inf, rep=0, on_usage=None):
        """One run of ``case`` behind, or compared with, the cassette ``reference``. Returns its record (with
        ``live_tokens`` and ``source``: "replay", "reached" or "fresh"), the answers it got, why it has no outcome
        if it has none (``reason``: a limit, "diverged" for a replay-only run the cassette cannot finish, or
        "infrastructure"), whether it replayed to the end, and for a fresh run how its answers compare with the
        cassette."""
        model, canonical = model_name(self.backend), self.backend == "llm"
        meter = MeteredClient(self.backend, budget, self.max_calls, on_usage)
        # the model's client is reused from run to run; the meter (its counts and limits) is new for each run
        meter.inner = self._client
        meter.model_id = model
        if fresh:
            client = Compare(meter, reference, canonical_ids=canonical)
        else:
            client = ReplayFirstClient(reference, model, canonical, None if replay_only else meter)
        client.begin()
        limited = LimitedClient(client, model, self.max_calls)
        tee = Tee(limited, canonical_ids=canonical)
        coverage = CoverageSession(self.sut.path)
        coverage.begin("case")
        try:
            with in_front(self.backend, tee):
                record = run_case(self.sut, case, backend=self.backend, rep=rep)
        finally:
            self._client = meter.inner
            functions = coverage.finish()
        attach_code_functions(record, functions.get("case", set()))
        reason = "call_limit" if limited.stopped else meter.stopped
        missed = getattr(client, "missed", 0)
        if replay_only and missed and not reason:
            reason = "diverged"
        if not reason and record["classification"] == "INFRA_INVALID":
            reason = "infrastructure"
        record.update(live_tokens=meter.tokens, source="fresh" if fresh else "replay" if not missed else "reached")
        return {
            "record": record,
            "answers": tee.seen,
            "reason": reason,
            "replayed": not fresh and not missed,
            "comparison": client.counts() if fresh else {},
            "requests": limited.calls,
            "pending_request": meter.pending_request,
        }


def _case_key(test_id):
    """A test's file name in the generation's folders: a digest of its id."""
    return hashlib.sha256(test_id.encode()).hexdigest()[:24]


def _merge_cassette(observations, destination, model):
    """Write the new cassette: the answers the runs on the accepted app got, and for a request answered in more
    than one way, the most frequent over all the runs (``Tee.write``). The parent's answers to requests the
    accepted app no longer makes are not kept."""
    tee = Tee(SimpleNamespace(model_id=model))
    for observation in observations:
        for key, answers in observation["answers"].items():
            target = tee.seen.setdefault(key, {})
            for said, (answer, count) in answers.items():
                target.setdefault(said, [answer, 0])[1] += count
    tee.write(destination)


def _events(generation):
    """Every attempt of the refresh so far, in order (``_attempt``)."""
    return [read_json(path) for path in sorted((generation / "attempts").glob("*.json"))]


def _spend(generation):
    """The model tokens of every attempt so far: what the refresh has spent of its budget."""
    return sum(event.get("tokens") or 0 for event in _events(generation))


def _attempt(generation, runner, case, reference, phase, allowance, **options):
    """One attempt at a run of ``case``, with what is left of the budget: the allowance minus what every attempt so
    far spent. It is saved as a file of its own under ``attempts/`` before it starts ("in_flight"), as its tokens
    grow, and when it ends, so that a refresh stopped during a request keeps that request, marked pending, rather
    than counting it as free."""
    attempt_count = sum(1 for _ in (generation / "attempts").glob("*.json"))
    path = generation / "attempts" / f"{attempt_count:07d}.json"
    event = {"test": case.id, "phase": phase, "tokens": 0, "state": "in_flight", "pending_request": False}
    atomic_json(path, event)

    def persist_usage(tokens, pending):
        event.update(tokens=tokens, pending_request=pending)
        atomic_json(path, event)

    result = runner.run(
        case, reference, budget=max(0, allowance - _spend(generation)), on_usage=persist_usage, **options
    )
    event.update(
        tokens=result["record"]["live_tokens"],
        state=result["reason"] or "valid",
        record=result["record"],
        comparison=result["comparison"],
        pending_request=result["pending_request"],
    )
    atomic_json(path, event)
    return result


def _valid_attempt(generation, runner, case, reference, phase, allowance, **options):
    """An attempt, made again once when its run was invalid (INFRA_INVALID): the model's server or the network can
    fail once. A run with replay only (steps 1 and 3) makes a single attempt: it asks no model, so a second one
    would get the same answers and, under condition D, end the same way. A limit or an invalid run is no outcome:
    the caller ends the refresh as unresolved."""
    result = _attempt(generation, runner, case, reference, phase, allowance, **options)
    if result["reason"] == "infrastructure":
        result = _attempt(generation, runner, case, reference, phase, allowance, **options)
    return result


def _report(generation, status, reason=None, **details):
    """Write the refresh's report, ``refresh.json``: its status ("complete", "blocked" or "unresolved") and why,
    the model tokens spent, in all and by phase, the attempts cut off during a request (their cost is unknown), and
    ``details``."""
    events = _events(generation)
    report = {
        "generation": generation.name,
        "status": status,
        "reason": reason,
        "live_tokens": sum(event.get("tokens") or 0 for event in events),
        "unknown_cost_attempts": sum(bool(e.get("pending_request")) for e in events),
        "tokens_by_phase": {
            phase: sum(e.get("tokens") or 0 for e in events if e["phase"] == phase)
            for phase in sorted({e["phase"] for e in events})
        },
        **details,
    }
    atomic_json(generation / "refresh.json", report)
    return report


def refresh(
    source,
    history_dir,
    store,
    name,
    *,
    backend="vllm",
    serving_id,
    reps=3,
    audit_sample=20,
    audit_reps=2,
    seed=0,
    budget=1.0,
    max_calls=128,
    resume=False,
    full=False,
    from_check=None,
):
    """Record generation ``name`` of the accepted app in ``source`` (its sut folder) in ``store``, from the parent
    recording ``history_dir``, and make it the store's active baseline if every step passes (``_refresh_cases``).
    Returns the report, also saved as ``refresh.json``.

    - ``budget``: the model tokens the whole refresh may spend, resumes included, as a share of the parent's suite.
    - ``reps``: runs per test the change reaches (odd, so that a majority exists); ``audit_sample`` tests are
      audited, ``audit_reps`` times each, sampled with ``seed``; ``max_calls``: the calls one run may make.
    - ``full``: no reuse: every test runs with the model answering every request.
    - ``resume``: carry on a stopped refresh, with the same parent, app, catalog and settings; only the budget may
      be raised.
    - ``from_check``: a receipt of ``traceeval check --check-evidence`` on the same app, parent and serving setup,
      whose runs stand for new ones; their tokens are reported apart (``imported_live_tokens``).

    A new model, serving setup or catalog means no reuse. No change recorded on the parent and no stop threshold
    carries over.
    """
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", name):
        raise ValueError("generation name must be a simple name, at most 80 characters")
    if backend not in ("vllm", "llm"):
        raise ValueError("refresh needs a live vllm or llm endpoint for its uncached audit")
    if not serving_id or reps < 1 or reps % 2 == 0 or audit_sample < 1 or audit_reps < 1 or max_calls < 1:
        raise ValueError("use an explicit serving id, positive odd reps, and positive audit and call limits")
    if not math.isfinite(budget) or budget < 0:
        raise ValueError("refresh budget must be finite and nonnegative")
    source, store = Path(source).resolve(), Path(store).resolve()
    if not (source / "harness/runtime.py").is_file():
        raise ValueError("source must be the final application's sut directory")
    if source == store or source in store.parents:
        raise ValueError("the baseline store must be outside the source application")
    serving = serving_identity(backend, serving_id)
    with store_lock(store):
        generation = store / "generations" / name
        # A resume takes the parent from the generation's saved configuration: the store may already point at the
        # generation, when the resume comes after its promotion.
        previous = read_json(generation / "refresh_config.json") if resume and generation.exists() else None
        parent = resolve_history(previous["parent"] if previous else history_dir)
        if previous and resolve_history(history_dir) not in (parent, generation):
            raise ValueError("resume was given a different parent recording")
        parent_manifest = load_manifest(parent)
        parent_id = baseline_identity(parent)
        catalog_id = catalog_digest()
        # The parent's answers can be reused only if they came from the same model, judge, catalog, engine and
        # serving setup, with the app's own settings.
        compatible = (
            parent_manifest.get("model") == serving["model"]
            and parent_manifest.get("judge") == serving["judge"]
            and parent_manifest.get("catalog") == catalog_id
            and recording_engine(parent) == ("llm" if backend == "llm" else "replay")
            and not parent_manifest.get("baseline", {}).get("config")
            and parent_manifest.get("servers", []) == serving["servers"]
            and (not parent_manifest.get("serving") or parent_manifest["serving"] == serving)
        )
        # saved with the generation: a resume must give the same, the budget aside
        config = {
            "parent": str(parent),
            "parent_identity": parent_id,
            "app": tree_digest(source),
            "catalog": catalog_id,
            "serving": serving,
            "reps": reps,
            "audit_sample": audit_sample,
            "audit_reps": audit_reps,
            "seed": seed,
            "max_calls": max_calls,
            "full": full,
            "reuse": compatible and not full,
        }
        from .receipts import read_receipt

        receipt_digest, checked = read_receipt(from_check, config)
        if receipt_digest is not None:
            config["check_receipt"] = receipt_digest
        if previous is not None and config != previous:
            raise ValueError("resume requires the same parent, final source, catalog and serving policy")
        # the store's active pointer, made on the parent by the first refresh: a refresh starts from the active one
        active_path = store / "active.json"
        if not active_path.exists():
            atomic_json(active_path, pointer(parent, store))
        active = resolve_history(store)
        if active != parent and not (resume and active == generation):
            raise ValueError("the store has advanced: refresh from its active baseline")
        if generation.exists() and not resume:
            raise ValueError("generation already exists; use --resume or a new generation name")
        if not generation.exists():
            if resume:
                raise ValueError("there is no generation to resume")
            generation.parent.mkdir(parents=True, exist_ok=True)
            # staged in the store and moved into place in one step: the sealed copy of the app, the catalog and the
            # configuration
            with tempfile.TemporaryDirectory(prefix=".refresh-", dir=store) as temporary:
                staged = Path(temporary).resolve() / "generation"
                if store not in staged.parents or store not in generation.resolve().parents:
                    raise ValueError("generation paths must stay within the baseline store")
                shutil.copytree(source, baseline_copy(staged), ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
                shutil.copytree(CATALOG_ROOT, staged / "catalog")
                atomic_json(staged / "refresh_config.json", config)
                atomic_replace(staged, generation)
        # the sealed app and catalog must still be those of the configuration, and so must the workspace catalog
        if (
            tree_digest(baseline_copy(generation)) != config["app"]
            or catalog_digest() != config["catalog"]
            or tree_digest(generation / "catalog", suffixes={".yaml", ".yml"}) != config["catalog"]
        ):
            raise ValueError("the candidate snapshot or catalog changed")
        manifest = load_manifest(generation)
        # already complete (a resume after a crash at the very end): check it, and point the store at it again
        if manifest.get("generation", {}).get("state") == "complete":
            resolve_history(generation)  # still what was sealed
            atomic_json(active_path, pointer(generation, store))
            return read_json(generation / "refresh.json")
        history = History.load(parent)
        # the generation's manifest: "building" until complete; its learning is "stale" until changes are recorded on it
        manifest = {
            "app": config["app"],
            "catalog": config["catalog"],
            "model": serving["model"],
            "judge": serving["judge"],
            "servers": serving["servers"],
            "serving": serving,
            "python": platform.python_version(),
            "commit": _git("rev-parse", "--short", "HEAD"),
            "dirty": bool(_git("status", "--porcelain")),
            "baseline": {"backend": backend, "reps": reps, "workers": 1, "config": {}, "mixed_replay": config["reuse"]},
            "generation": {"name": name, "state": "building", "parent": parent_id, "learning": "stale"},
        }
        atomic_json(generation / "history/manifest.json", manifest)
        cases = load_catalog()
        if not cases:
            raise ValueError("cannot publish a baseline for an empty catalog")
        sut = load_sut(baseline_copy(generation))
        try:
            runner = ProbeRunner(sut, backend, max_calls)
            return _refresh_cases(generation, store, parent, history, cases, config, manifest, runner, budget, checked)
        finally:
            sut.unload()


def _refresh_cases(generation, store, parent, history, cases, config, manifest, runner, budget, checked):
    """The refresh's steps, for every test of the catalog. A step that fails ends the refresh with its report, the
    store's active pointer left on the parent.

    1. Each test runs on the sealed copy of the accepted app, with line coverage. With reuse (the parent's answers
       came from the same model, judge, catalog and serving setup), it first replays against the parent's cassette:
       a test that replays to the end keeps that run, its outcome, coverage and tokens, with no model call. A test
       the app's change reaches runs ``reps`` times, the cassette answering what it holds and the model the rest;
       runs of ``traceeval check --check-evidence`` on the same app can stand for some of them (``checked``).
       Without reuse every test runs ``reps`` times, the model answering every request.
    2. The runs become the generation's baseline, and their answers its cassette (each request's most frequent
       answer). No test may newly fail; a test that already failed on the parent may still fail.
    3. Every test must replay against the new cassette to the end, to its majority outcome.
    4. An audit runs a sample of the replayed tests (of all the tests, when none replayed) again, with the model
       answering every request; its answers never enter the cassette. Every audited request must be in the
       cassette with the same answer, and every audited outcome must stay the same.

    Then the generation is sealed and made the store's active baseline."""
    allowance = budget * history.total_cost()  # the refresh's budget in tokens
    parts = {}
    # step 1: the runs of each test, saved under cases/ as they come
    for case in cases:
        path = generation / "cases" / f"{_case_key(case.id)}.json"
        part = read_json(path) if path.exists() else {"test": case.id, "replayed": None, "observations": []}
        if part["replayed"] is None:  # not tried yet
            # replay against the parent's cassette: a run that replays to the end is the test's run
            if config["reuse"]:
                result = _attempt(
                    generation, runner, case, cassette_path(parent), "replay", allowance, replay_only=True
                )
                if result["reason"] not in (None, "diverged"):  # a limit or an invalid run: no outcome
                    return _report(generation, "unresolved", result["reason"], test=case.id)
                part["replayed"] = result["replayed"]
                if result["reason"] is None:
                    part["observations"].append(result)
            else:
                part["replayed"] = False
            # runs a check already paid for (``from_check``), for a test the change reaches
            if not part["replayed"] and case.id in checked:
                part["observations"] = checked[case.id][: config["reps"]]
                part["imported"] = len(part["observations"])
            atomic_json(path, part)
        # one run for a test that replayed to the end; ``reps`` for the others, behind the parent's cassette (or with
        # the model answering every request, without reuse)
        needed = 1 if part["replayed"] else config["reps"]
        while len(part["observations"]) < needed:
            result = _valid_attempt(
                generation,
                runner,
                case,
                cassette_path(parent),
                "record",
                allowance,
                fresh=not config["reuse"],
                rep=len(part["observations"]),
            )
            if result["reason"]:
                return _report(generation, "unresolved", result["reason"], test=case.id)
            part["observations"].append(result)
            atomic_json(path, part)
        parts[case.id] = part
        mode = "replayed" if part["replayed"] else "recorded"
        print(
            f"refresh {case.id}: {mode}, {_spend(generation):,.0f} live tokens",
            flush=True,
        )

    # step 2: the runs become the baseline, their answers the cassette; no test may newly fail (one that passes on
    # the parent, or that the parent does not have)
    observations = [obs for part in parts.values() for obs in part["observations"]]
    records = [obs["record"] for obs in observations]
    write_jsonl(generation / "history/baseline.jsonl", records)
    _merge_cassette(observations, cassette_path(generation), config["serving"]["model"])
    regressions = []
    expected = {}
    for test, part in parts.items():
        runs = [obs["record"] for obs in part["observations"]]
        passing = sum(rec["passed"] for rec in runs) >= len(runs) / 2
        if not passing and (test not in history.baseline or history.baseline_pass_rate(test) >= 0.5):
            regressions.append(test)
        # the majority outcome, which the new cassette (each request's most frequent answer) must replay to (step 3)
        expected[test] = passing
    if regressions:
        return _report(generation, "blocked", "new_baseline_failures", regressions=regressions)

    # step 3: every test replays against the new cassette to the end, to its majority outcome
    verified = {}
    for case in cases:
        path = generation / "verification" / f"{_case_key(case.id)}.json"
        if path.exists():
            result = read_json(path)
        else:
            result = _attempt(
                generation, runner, case, cassette_path(generation), "verify", allowance, replay_only=True
            )
            result.pop("answers")
            if not result["reason"]:
                atomic_json(path, result)
        # A limit or an invalid run is no outcome, as in step 1. A run the new cassette cannot finish (it lacks a
        # request the run makes) or that ends in another outcome disagrees with the cassette.
        if result["reason"] not in (None, "diverged"):
            return _report(generation, "unresolved", result["reason"], test=case.id)
        if result["reason"] or result["record"]["passed"] != expected[case.id]:
            return _report(generation, "unresolved", "candidate_cassette_disagrees", test=case.id)
        verified[case.id] = result

    # step 4, the audit: a sample of the tests that replayed (their answers are the parent's; with none, of all the
    # tests), run again with the model answering every request, compared with the new cassette
    replayed = sorted(test for test, part in parts.items() if part["replayed"])
    population = replayed or sorted(parts)
    sample = random.Random(config["seed"]).sample(population, min(config["audit_sample"], len(population)))
    audit = []
    case_map = {case.id: case for case in cases}
    for test in sample:
        for rep in range(config["audit_reps"]):
            path = generation / "audit" / f"{_case_key(test)}-{rep}.json"
            if path.exists():
                result = read_json(path)
            else:
                result = _valid_attempt(
                    generation,
                    runner,
                    case_map[test],
                    cassette_path(generation),
                    "audit",
                    allowance,
                    fresh=True,
                    rep=rep,
                )
                result.pop("answers")  # audit answers never enter the baseline cassette
                if not result["reason"]:
                    atomic_json(path, result)
            if result["reason"]:
                return _report(generation, "unresolved", result["reason"], test=test, audit_sample=sample)
            audit.append(result)
            print(f"audit {test} rep {rep}: {result['comparison']}", flush=True)

    # every audited request must be in the cassette, with the same answer, and every audited outcome the replay's
    counts = Counter()
    for result in audit:
        counts.update(result["comparison"])
    outcome_changes = [
        result["record"]["test_id"]
        for result in audit
        if outcome(result["record"]) != outcome(verified[result["record"]["test_id"]]["record"])
    ]
    details = {
        "cases": len(cases),
        "replayed": len(replayed),
        "reached": len(cases) - len(replayed),
        "imported_observations": sum(part.get("imported", 0) for part in parts.values()),
        "imported_live_tokens": sum(
            obs["record"]["live_tokens"]
            for part in parts.values()
            for obs in part["observations"][: part.get("imported", 0)]
        ),
        "reuse": config["reuse"],
        "audit_sample": sample,
        "audit_population": "replayed" if replayed else "all_cases",
        "audit_reps": config["audit_reps"],
        "audit_answers": dict(counts),
        "audit_outcome_changes": sorted(set(outcome_changes)),
        "baseline_tokens": sum(
            sum(o["record"]["tokens"] for o in p["observations"]) / len(p["observations"]) for p in parts.values()
        ),
        "parent_tokens": history.total_cost(),
        "learning": "stale: no training variants or stop thresholds inherited",
    }
    if counts["differ"] or outcome_changes or counts["known"] != counts["requests"]:
        return _report(generation, "blocked", "repeatability_drift", **details)
    # nothing the generation rests on may have changed meanwhile: the parent, the catalog, the sealed app
    if baseline_identity(parent) != config["parent_identity"] or catalog_digest() != config["catalog"]:
        return _report(generation, "unresolved", "inputs_changed_during_refresh", **details)
    if tree_digest(baseline_copy(generation)) != config["app"]:
        return _report(generation, "unresolved", "snapshot_changed_during_refresh", **details)
    # The replay of the original app (here the accepted app) against its own cassette, step 3's runs: the
    # "baseline" rows of history/replay_first.jsonl, which the changes recorded on the generation later are read
    # against.
    write_jsonl(
        generation / "history/replay_first.jsonl",
        [
            {
                "variant": "baseline",
                "test_id": test,
                "replayed": True,
                "passed": record["passed"],
                "failed_checks": record["failed_checks"],
                "tokens": record["tokens"],
                "requests": verified[test]["requests"],
                "diverged_in": None,
                "tools": record["tools"],
                "final_message": record["final_message"],
                "state_digest": record["state_digest"],
            }
            for test, result in verified.items()
            for record in [result["record"]]
        ],
    )
    manifest["generation"].update(
        state="complete",
        identity=baseline_identity(generation),
        completed_at=datetime.now(timezone.utc).isoformat(),
    )
    # Publish the report before the seal, and the seal before the active pointer. A resume repairs a crash
    # between either of the final two atomic writes without running the model again.
    report = _report(generation, "complete", **details)
    atomic_json(generation / "history/manifest.json", manifest)
    atomic_json(store / "active.json", pointer(generation, store))
    return report
