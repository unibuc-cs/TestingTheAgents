"""Failure diagnosis must establish a reproducer, handle interactions, and preserve inconclusive evidence."""

import json
from types import SimpleNamespace

import pytest

from traceeval.experiment.isolation import Probe, failure_signature, isolate_failure, reduce_batch
from traceeval.experiment.live import CaseRunner, MeteredClient, Observation, RunLimit, confirm_case


@pytest.mark.parametrize("culprits", [{"A"}, {"D"}, {"A", "D"}])
def test_one_of_several_independent_culprits_is_confirmed(culprits):
    def evaluate(part):
        return Probe(part, bool(set(part) & culprits))

    result = reduce_batch("ABCD", "ABCD", evaluate)
    assert result.status == "culprit" and result.minimal
    assert len(result.members) == 1 and set(result.members) <= culprits
    assert len({p.members for p in result.probes}) == len(result.probes)
    assert any(p.members == tuple(result.members) and p.reproduced for p in result.probes)


@pytest.mark.parametrize("suspects", ["ABCD", "A", "", "CD"])
def test_interactions_can_include_members_that_pass_alone(suspects):
    def evaluate(part):
        return Probe(part, {"A", "D"} <= set(part))

    result = reduce_batch("ABCD", suspects, evaluate)
    assert result.status == "combination" and result.minimal
    assert result.members == ["A", "D"]
    assert all(not p.reproduced for p in result.probes if len(p.members) < 2)


def test_passing_half_does_not_imply_other_half_fails():
    result = reduce_batch("AB", "A", lambda part: Probe(part, len(part) == 2))
    assert result.status == "combination" and result.members == ["A", "B"]
    assert {p.members for p in result.probes} == {(), ("A",), ("B",), ("A", "B")}


def test_nonmonotone_failures_still_return_a_verified_reproducer():
    # B masks A, but C restores the failure. No monotonicity assumption is available.
    result = reduce_batch("ABC", "ABC", lambda p: Probe(p, "A" in p and ("B" not in p or "C" in p)))
    assert result.status == "culprit" and result.members == ["A"]


@pytest.mark.parametrize("reason", ["budget", "call_limit", "infrastructure"])
def test_limits_keep_the_last_confirmed_set(reason):
    def evaluate(part):
        return Probe(
            part,
            False if not part else True if len(part) == 4 else None,
            reason if 0 < len(part) < 4 else None,
            tokens=5,
        )

    result = reduce_batch("ABCD", "AB", evaluate)
    assert result.status == "unresolved" and not result.minimal and result.members == list("ABCD")
    assert result.reason == reason and result.tokens == 15


def test_an_invalid_subset_cannot_prove_minimality():
    result = reduce_batch(
        "AB",
        "AB",
        lambda p: Probe(
            p, False if not p else True if len(p) == 2 else None, "invalid_subset" if len(p) == 1 else None
        ),
    )
    assert result.status == "unresolved" and result.reason == "minimality_unresolved"


@pytest.mark.parametrize(
    "baseline,full,reason", [(True, True, "baseline_reproduces"), (False, False, "failure_not_reproduced")]
)
def test_unreproduced_or_preexisting_failures_are_not_blamed(baseline, full, reason):
    result = reduce_batch("AB", "A", lambda p: Probe(p, full if p else baseline))
    assert result.status == "unresolved" and result.reason == reason


def record(passed=False, checks=None, classification=None, error=None):
    return {
        "passed": passed,
        "failed_checks": checks if checks is not None else ["state:published"],
        "classification": classification or ("PASS" if passed else "AGENT_FAILURE"),
        "error": error,
        "latency_ms": 1,
    }


def test_signature_distinguishes_assertions_and_unrelated_exceptions():
    assert failure_signature(record(checks=["b", "a"])) == failure_signature(record(checks=["a", "b"]))
    assert failure_signature(record(checks=["a"])) != failure_signature(record(checks=["b"]))
    assert failure_signature(record(classification="INFRA_INVALID")) is None
    assert failure_signature(record(True)) is None
    assert failure_signature(record(checks=[], error="ValueError: x")) != failure_signature(
        record(checks=[], error="TypeError: y")
    )


@pytest.mark.parametrize(
    "votes,expected",
    [([True, True], True), ([True, False, True], True), ([False, True, False], False), ([False, False], False)],
)
def test_diagnosis_confirms_reproduction_and_nonreproduction(votes, expected):
    observations = iter(Observation(record(not vote), 10, False) for vote in votes)
    result = confirm_case(lambda again: next(observations), lambda r: not r["passed"], True, True)
    assert result.matched is expected and result.cost == 10 * len(votes)


def test_a_limit_during_confirmation_does_not_become_a_failure():
    observations = iter([Observation(record(), 10, False), Observation(record(), 3, False, "budget")])
    result = confirm_case(lambda again: next(observations), lambda r: not r["passed"], True, True)
    assert result.matched is None and result.reason == "budget" and result.cost == 13


def test_a_replayed_outcome_needs_no_extra_confirmation():
    result = confirm_case(lambda again: Observation(record(), 0, True), lambda r: not r["passed"], True, True)
    assert result.matched and len(result.observations) == 1


def test_meter_stops_before_next_call_and_counts_the_inflight_overrun(monkeypatch):
    calls = []

    def create(**request):
        calls.append(request)
        return SimpleNamespace(usage=SimpleNamespace(prompt_tokens=6, completion_tokens=5))

    monkeypatch.setattr(
        "traceeval.experiment.live.new_client",
        lambda _, **kw: SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))),
    )
    meter = MeteredClient("fake", budget=10)
    meter.create()
    with pytest.raises(RunLimit, match="budget"):
        meter.create()
    assert meter.tokens == 11 and len(calls) == 1


def test_call_limit_also_bounds_zero_token_replies():
    meter = MeteredClient("fake", max_calls=1)
    meter.inner = SimpleNamespace(
        chat=SimpleNamespace(
            completions=SimpleNamespace(
                create=lambda **kw: SimpleNamespace(usage=SimpleNamespace(prompt_tokens=0, completion_tokens=0))
            )
        )
    )
    meter.create()
    with pytest.raises(RunLimit, match="call_limit"):
        meter.create()


def test_live_probes_ignore_broad_caches_and_replay_can_use_them(monkeypatch):
    options = []

    def create(backend, **kwargs):
        options.append((backend, kwargs))
        return SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **kw: SimpleNamespace(usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1))
                )
            )
        )

    monkeypatch.setattr("traceeval.experiment.live.new_client", create)
    for engine in ("vllm", "llm", "replay"):
        MeteredClient(engine).create()
    assert options == [("vllm", {"use_cache": False}), ("llm", {"use_cache": False}), ("replay", {"use_cache": True})]


def test_diagnosis_cannot_send_unmetered_calls_to_a_different_judge(monkeypatch, tmp_path):
    monkeypatch.setenv("TRACEEVAL_JUDGE", "qwen")
    with pytest.raises(ValueError, match="same model"):
        CaseRunner(tmp_path, "vllm", budget=10)


def test_unrelated_baseline_failure_stops_diagnosis(monkeypatch, tmp_path):
    from traceeval.mutation import materialize_variant

    materialize_variant(None, tmp_path / "variants")
    monkeypatch.setattr(CaseRunner, "once", lambda *a: Observation(record(checks=["other"]), 0, True))
    result = isolate_failure(
        ["config_disable_validate_links"],
        [],
        SimpleNamespace(id="T"),
        failure_signature(record()),
        tmp_path,
        "replay",
        0,
    )
    assert result.status == "unresolved" and result.reason == "baseline_fails"
    assert len(result.probes) == 1


def test_runner_charges_invalid_attempts_too(monkeypatch, tmp_path):
    client = SimpleNamespace(live=None, missed=1, begin=lambda: None)
    monkeypatch.setattr("traceeval.experiment.live.cassette_client", lambda *a: client)
    runner = CaseRunner(tmp_path, "replay")
    attempts = []

    def execute(*args, **kw):
        attempts.append(1)
        runner.meter.tokens += 7
        return record(classification="INFRA_INVALID")

    monkeypatch.setattr("traceeval.experiment.live.run_case", execute)
    outcome = runner.once(None, SimpleNamespace(id="T"), "V")
    assert outcome.unresolved == "infrastructure" and outcome.cost == 14 and len(attempts) == 2
    assert sum(e["tokens"] for e in runner.events) == 14


def test_isolation_on_real_patches_replays_without_model_and_keeps_cassette(tmp_path, monkeypatch):
    from traceeval.catalog import load_catalog
    from traceeval.experiment.runner import record_baseline
    from traceeval.experiment.sutloader import load_sut
    from traceeval.mutation import get_mutation, materialize_variant

    case = next(c for c in load_catalog() if c.id == "PUB-01")
    # This config mutation changes final state without changing the conversation, so diagnosis is free.
    record_baseline(tmp_path, reps=1, backend="replay")
    cassette = tmp_path / "history" / "cassette.jsonl"
    before = cassette.read_bytes()
    culprit = "config_disable_validate_links"
    path, _ = materialize_variant(get_mutation(culprit), tmp_path / "probe")
    sut = load_sut(path)
    try:
        observation = CaseRunner(tmp_path, "replay", budget=0).once(sut, case, culprit)
    finally:
        sut.unload()
    assert not observation.record["passed"] and observation.replayed
    result = isolate_failure(
        [culprit, "benign_code_rename_locals"],
        [culprit],
        case,
        failure_signature(observation.record),
        tmp_path,
        "replay",
        0,
    )
    assert result.status == "culprit" and result.members == [culprit] and result.tokens == 0
    assert cassette.read_bytes() == before
    assert json.loads(json.dumps(result.to_dict()))["minimal"]
    # The public check retains the regression verdict and saves a separate, inspectable diagnosis.
    from traceeval.experiment.check import check
    from traceeval.mutation.catalog import BATCHES, batch

    change = batch("batch_isolation_test", "Isolation integration", [culprit, "benign_code_rename_locals"])
    monkeypatch.setattr("traceeval.mutation.catalog.BATCHES", [*BATCHES, change])
    output = tmp_path / "diagnosis.json"
    log = check(
        change.id, tmp_path, 1.0, "replay", confirm=True, isolate=True, isolation_budget=0, isolation_output=output
    )
    assert log.stop_reason == "regression" and log.isolation["status"] == "culprit"
    assert json.loads(output.read_text())["members"] == [culprit]
    assert cassette.read_bytes() == before
