"""A daily baseline must survive interruption, preserve evidence and reject regressions or model drift."""

import copy
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from traceeval.catalog import load_catalog
from traceeval.experiment import refresh as module
from traceeval.experiment.generations import baseline_identity, fresh_learning, resolve_history, store_lock
from traceeval.experiment.history import History
from traceeval.experiment.manifest import load_manifest
from traceeval.experiment.runner import record_baseline
from traceeval.llm.chat import new_client
from traceeval.mutation import get_mutation, materialize_variant


@pytest.fixture
def daily(tmp_path, monkeypatch):
    cases = [case for case in load_catalog() if case.id in ("PUB-01", "AST-01")]
    monkeypatch.delenv("TRACEEVAL_JUDGE", raising=False)
    monkeypatch.setattr("traceeval.experiment.runner.load_catalog", lambda: cases)
    monkeypatch.setattr(module, "load_catalog", lambda: cases)
    parent = tmp_path / "parent"
    records = record_baseline(parent, reps=1, backend="replay")
    assert all(record["passed"] for record in records)
    old = load_manifest(parent)
    monkeypatch.setattr(
        module,
        "serving_identity",
        lambda backend, serving_id: {
            "backend": backend,
            "model": old["model"],
            "judge": old["judge"],
            "id": serving_id,
            "servers": [],
        },
    )
    recorded = new_client("replay")
    drift_text = next(record["final_message"] for record in records if record["test_id"] == "AST-01")
    calls = []
    behavior = {"mode": "repeat"}

    def create(**request):
        calls.append(request)
        if behavior["mode"] == "infra":
            raise ConnectionError("offline")
        scripted_request = copy.deepcopy(request)
        if behavior["mode"] == "drift":
            # The scripted model gives the same subsequent answers when the deliberately added whitespace
            # returns in an assistant message or a delegated tool result. Those are still fresh, changed calls
            # as observed by Compare; only this test double's lookup normalizes them.
            for message in scripted_request.get("messages", []):
                if isinstance(message.get("content"), str):
                    message["content"] = (
                        message["content"]
                        .replace(drift_text + " ", drift_text)
                        .replace(json.dumps(drift_text + " ")[1:-1], json.dumps(drift_text)[1:-1])
                    )
        response = copy.deepcopy(recorded.chat.completions.create(**scripted_request))
        if behavior["mode"] == "drift" and response.choices[0].message.content == drift_text:
            message = response.choices[0].message
            message.content = (message.content or "") + " "
        return response

    def factory(backend, **options):
        assert backend == "vllm" and options == {"use_cache": False}
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))

    monkeypatch.setattr("traceeval.experiment.live.new_client", factory)
    source, _ = materialize_variant(get_mutation("benign_code_comment_docstring"), tmp_path / "accepted")
    store = tmp_path / "daily"

    def run(name="day1", **kwargs):
        return module.refresh(
            source, parent, store, name, serving_id="fixture-exact", audit_sample=2, audit_reps=1, reps=1, **kwargs
        )

    return SimpleNamespace(
        parent=parent, source=source, store=store, cases=cases, run=run, calls=calls, behavior=behavior, tmp=tmp_path
    )


def test_two_days_refresh_dependencies_without_mutating_parent(daily):
    before = baseline_identity(daily.parent)
    first = daily.run()
    assert first["status"] == "complete" and first["replayed"] == 2
    assert first["tokens_by_phase"]["replay"] == 0 and first["tokens_by_phase"]["audit"] > 0
    day1 = resolve_history(daily.store)
    assert day1 == daily.store / "generations/day1"
    new, old = History.load(day1), History.load(daily.parent)
    assert new.deps("PUB-01") != old.deps("PUB-01")  # line dependencies moved with the new source
    assert new.cost("PUB-01") == old.cost("PUB-01") > 0  # free replay does not imply a zero-cost test
    assert not new.variants and not (day1 / "history/stop_values.json").exists()
    day1_identity = baseline_identity(day1)
    path = daily.source / "services/workflow.py"
    path.write_text("# Second accepted day\n" + path.read_text())
    second = module.refresh(
        daily.source,
        daily.store,
        daily.store,
        "day2",
        backend="vllm",
        serving_id="fixture-exact",
        reps=1,
        audit_sample=1,
        audit_reps=1,
    )
    assert second["status"] == "complete" and resolve_history(daily.store).name == "day2"
    assert baseline_identity(daily.parent) == before and baseline_identity(day1) == day1_identity


def test_probe_reuses_uncached_client_with_fresh_meter_and_requests(daily, monkeypatch):
    from traceeval.experiment import live
    from traceeval.experiment.replay_first import cassette_path
    from traceeval.experiment.sutloader import load_sut

    original, opened = live.new_client, []

    def factory(backend, **options):
        opened.append((backend, options))
        return original(backend, **options)

    monkeypatch.setattr(live, "new_client", factory)
    sut = load_sut(daily.source)
    try:
        runner = module.ProbeRunner(sut, "vllm")
        first = runner.run(daily.cases[0], cassette_path(daily.parent), fresh=True)
        calls = len(daily.calls)
        second = runner.run(daily.cases[0], cassette_path(daily.parent), fresh=True)
        assert opened == [("vllm", {"use_cache": False})]
        assert calls > 0 and len(daily.calls) == 2 * calls
        assert first["record"]["live_tokens"] == second["record"]["live_tokens"] > 0
        assert first["comparison"] == second["comparison"] and not second["reason"]
        stopped = runner.run(daily.cases[0], cassette_path(daily.parent), fresh=True, budget=0)
        assert stopped["reason"] == "budget" and stopped["record"]["live_tokens"] == 0
        assert len(daily.calls) == 2 * calls
    finally:
        sut.unload()


def test_budget_resume_reuses_checkpointed_cases(daily, monkeypatch):
    assert daily.run(budget=0)["status"] == "unresolved"
    assert resolve_history(daily.store) == daily.parent
    original = module.ProbeRunner.run
    resumed = []

    def observe(self, *args, **kwargs):
        resumed.append(kwargs)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(module.ProbeRunner, "run", observe)
    result = daily.run(resume=True, budget=2)
    assert result["status"] == "complete" and len(resumed) == 2
    assert all(call.get("fresh") for call in resumed)


def test_answer_drift_blocks_even_when_test_outcomes_agree(daily):
    daily.behavior["mode"] = "drift"
    result = daily.run(budget=3)
    assert result["status"] == "blocked" and result["reason"] == "repeatability_drift"
    assert result["audit_answers"]["differ"] > 0
    assert result["audit_outcome_changes"] == []
    assert resolve_history(daily.store) == daily.parent


def test_infrastructure_is_unresolved_and_audit_answers_are_not_published(daily):
    daily.behavior["mode"] = "infra"
    result = daily.run()
    assert result["status"] == "unresolved" and result["reason"] == "infrastructure"
    assert len(daily.calls) == 2  # one retry, both uncached
    assert resolve_history(daily.store) == daily.parent


def test_new_failure_blocks_before_spending_on_audit(daily):
    get_mutation("config_disable_validate_links").apply(daily.source)
    result = daily.run()
    assert result["status"] == "blocked" and "PUB-01" in result["regressions"]
    assert not any(event["phase"] == "audit" for event in module._events(daily.store / "generations/day1"))
    assert resolve_history(daily.store) == daily.parent


@pytest.mark.parametrize("changed", ["source", "parent", "serving"])
def test_resume_refuses_changed_inputs(daily, changed):
    daily.run(budget=0)
    options = {}
    if changed == "source":
        with (daily.source / "services/links.py").open("a") as stream:
            stream.write("\n# changed after checkpoint\n")
    elif changed == "parent":
        with (daily.parent / "history/baseline.jsonl").open("a") as stream:
            stream.write("\n")
    else:
        options["reps"] = 3
    if options:
        with pytest.raises(ValueError, match="resume"):
            module.refresh(
                daily.source, daily.parent, daily.store, "day1", serving_id="new-server", resume=True, reps=3
            )
    else:
        with pytest.raises(ValueError, match="resume|changed"):
            daily.run(resume=True)


def test_crash_during_publication_is_repaired_without_model_calls(daily, monkeypatch):
    write = module.atomic_json
    failed = []

    def interrupt(path, value):
        if Path(path).name == "active.json" and "day1" in value["history"] and not failed:
            failed.append(True)
            raise OSError("simulated interruption")
        return write(path, value)

    monkeypatch.setattr(module, "atomic_json", interrupt)
    with pytest.raises(OSError, match="simulated"):
        daily.run()
    count = len(daily.calls)
    assert resolve_history(daily.store) == daily.parent
    assert daily.run(resume=True)["status"] == "complete"
    assert len(daily.calls) == count and resolve_history(daily.store).name == "day1"


def test_full_refresh_bypasses_parent_and_has_separate_audit(daily):
    result = daily.run(full=True, budget=3)
    assert result["status"] == "complete" and not result["reuse"] and result["replayed"] == 0
    assert result["tokens_by_phase"]["record"] > 0 and result["tokens_by_phase"]["audit"] > 0


def test_incomplete_and_tampered_generations_cannot_be_used(daily):
    daily.run(budget=0)
    generation = daily.store / "generations/day1"
    with pytest.raises(ValueError, match="not complete"):
        resolve_history(generation)
    daily.run(resume=True, budget=3)
    with (generation / "history/cassette.jsonl").open("a") as stream:
        stream.write("\n")
    with pytest.raises(ValueError, match="changed|modified"):
        resolve_history(daily.store)


def test_completed_baseline_cannot_be_overwritten(daily):
    daily.run()
    generation = resolve_history(daily.store)
    with pytest.raises(ValueError, match="immutable"):
        record_baseline(generation, backend="replay", reps=1)


def test_store_writers_exclude_each_other(tmp_path):
    with store_lock(tmp_path):
        with pytest.raises(ValueError, match="another refresh"):
            with store_lock(tmp_path):
                pytest.fail("two writers acquired the same store")


def test_invalid_generation_name_does_not_write(daily):
    with pytest.raises(ValueError, match="generation name"):
        daily.run(name="../escape")
    assert not daily.store.exists()


def test_cached_application_loops_are_bounded_without_live_calls(daily):
    result = daily.run(max_calls=1)
    assert result["status"] == "unresolved" and result["reason"] == "call_limit"
    assert result["live_tokens"] == 0 and not daily.calls
    assert resolve_history(daily.store) == daily.parent


@pytest.mark.parametrize(
    "reason, reported",
    [("call_limit", "call_limit"), ("infrastructure", "infrastructure"), ("diverged", "candidate_cassette_disagrees")],
)
def test_verification_tells_no_outcome_from_a_disagreement(daily, monkeypatch, reason, reported):
    """Step 3: a limit or an invalid run is no outcome, as in every step; a run the new cassette cannot finish
    disagrees with it."""
    run = module.ProbeRunner.run

    def verify(self, case, reference, **options):
        result = run(self, case, reference, **options)
        if options.get("replay_only") and "generations" in Path(reference).parts:  # step 3: the new cassette
            result["reason"] = reason
        return result

    monkeypatch.setattr(module.ProbeRunner, "run", verify)
    result = daily.run()
    assert result["status"] == "unresolved" and result["reason"] == reported
    assert resolve_history(daily.store) == daily.parent


def test_changed_server_forces_cold_recording(daily, monkeypatch):
    original = module.serving_identity
    monkeypatch.setattr(module, "serving_identity", lambda *args: {**original(*args), "servers": [{"version": "new"}]})
    result = daily.run(budget=3)
    assert result["status"] == "complete" and not result["reuse"]
    assert result["tokens_by_phase"]["record"] > 0


def test_crash_keeps_known_spend_and_marks_the_pending_request(tmp_path):
    def interrupted(case, reference, *, on_usage, **kwargs):
        on_usage(123, False)
        on_usage(123, True)
        raise KeyboardInterrupt

    runner = SimpleNamespace(run=interrupted)
    with pytest.raises(KeyboardInterrupt):
        module._attempt(tmp_path, runner, SimpleNamespace(id="case"), None, "audit", 1000)
    report = module._report(tmp_path, "unresolved", "interrupted")
    assert report["live_tokens"] == 123 and report["unknown_cost_attempts"] == 1


def test_new_generation_disables_old_thresholds_until_recalibration(daily, monkeypatch):
    from traceeval.experiment.manifest import write_manifest
    from traceeval.experiment.stopping import clean_threshold

    daily.run()
    generation = resolve_history(daily.store)
    assert not fresh_learning(load_manifest(generation))
    tau, learn, _ = clean_threshold(generation, History.load(generation), {}, None, 0.1, [])
    assert tau == -float("inf") and not learn
    monkeypatch.setattr("traceeval.experiment.manifest._servers", lambda backend: [])
    with pytest.raises(ValueError, match="serving-id"):
        write_manifest(generation, "changes", backend="vllm", reps=3, workers=1, config={})
    write_manifest(generation, "changes", backend="vllm", reps=3, workers=1, config={}, serving_id="fixture-exact")
    assert fresh_learning(load_manifest(generation))
    assert resolve_history(generation) == generation  # training metadata does not break the baseline's seal


def test_threshold_cache_tracks_new_observations_not_just_variant_names(daily, monkeypatch):
    from traceeval.experiment import stopping
    from traceeval.mutation.changeset import compute_changeset

    history = History.load(daily.parent)
    cs = compute_changeset(daily.source, daily.source, name="unchanged")
    computations = []
    monkeypatch.setattr(stopping.Replays, "load", lambda path: SimpleNamespace(rows={}))

    def values(*args):
        computations.append(True)
        return {"code": [0.2] * 9}

    monkeypatch.setattr(stopping, "stop_values", values)
    for _ in range(2):
        assert stopping.clean_threshold(daily.parent, history, {}, cs, 0.1, [])[0] == 0.2
    assert len(computations) == 1
    history.baseline["PUB-01"].runs[0]["tokens"] += 1
    stopping.clean_threshold(daily.parent, history, {}, cs, 0.1, [])
    assert len(computations) == 2
    stopping.clean_threshold(daily.parent, history, {}, cs, 0.1, [], strategy="adaptive_factorized")
    assert len(computations) == 3
    stopping.clean_threshold(daily.parent, history, {}, cs, 0.1, [], strategy="adaptive_factorized")
    assert len(computations) == 3


def test_check_uses_the_generation_snapshot_and_checks_serving_provenance(daily, monkeypatch):
    from traceeval.experiment.check import check

    daily.run()
    before = len(daily.calls)
    result = check(str(daily.source), daily.store, 1, "vllm")
    assert result.stop_reason == "exhausted" and result.cost == 0 and len(daily.calls) == before
    original = module.serving_identity
    monkeypatch.setattr(module, "serving_identity", lambda *args: {**original(*args), "model": "another model"})
    with pytest.raises(ValueError, match="serving setup"):
        check(str(daily.source), daily.store, 1, "vllm")


def test_refresh_reuses_matching_live_check_evidence(daily):
    from traceeval.experiment.check import check

    # Missing parent answers make both cases reach the model; the scripted live client still has its full fixture.
    (daily.parent / "history/cassette.jsonl").write_text("")
    receipt = daily.tmp / "check.json"
    log = check(str(daily.source), daily.parent, 3, "vllm", check_evidence=receipt, serving_id="fixture-exact")
    assert log.stop_reason == "exhausted"
    checked = json.loads(receipt.read_text())
    assert len(checked["observations"]) == 2 and checked["live_tokens"] > 0
    result = daily.run(from_check=receipt, budget=3)
    assert result["status"] == "complete" and result["imported_observations"] == 2
    assert result["imported_live_tokens"] == checked["live_tokens"]
    assert result["tokens_by_phase"].get("record", 0) == 0
    assert result["tokens_by_phase"]["audit"] > 0  # checking never substitutes for the fresh audit


@pytest.mark.parametrize("strategy", ["adaptive_bayes", "adaptive_factorized"])
def test_check_by_default_runs_uninformative_tests(daily, monkeypatch, capsys, strategy):
    """With no miss rate a check never stops early as clean: it runs even the tests that cannot move P(broken)."""
    from traceeval.experiment.check import check
    from traceeval.mutation.changeset import ChangedComponent, ChangeSet
    from traceeval.selection.adaptive_bayes import AdaptiveBayes

    (daily.parent / "history/cassette.jsonl").write_text("")
    change = ChangeSet(
        "no_observed_dependency", components=[ChangedComponent("config:unseen", "config", "config.yaml")]
    )
    monkeypatch.setattr("traceeval.experiment.check.compute_changeset", lambda *a, **k: change)
    monkeypatch.setattr(AdaptiveBayes, "sensitivity", lambda *a, **k: 0.0)
    log = check(str(daily.source), daily.parent, 3, "vllm", strategy=strategy)
    assert log.stop_reason == "exhausted" and set(log.executed) == {c.id for c in daily.cases}
    assert log.cost > 0
    assert "no early clean stop" in capsys.readouterr().out


def test_a_batch_on_a_generation_replays_its_members_on_the_sealed_copy(daily, monkeypatch):
    """The day's map applies each member alone to the app the batch is made from: for a generation, its sealed
    copy, not traceeval/sut."""
    import traceeval.mutation as mutation
    from traceeval.experiment.check import check
    from traceeval.experiment.manifest import baseline_copy
    from traceeval.mutation.catalog import BATCHES, batch

    daily.run()
    members = ["config_disable_validate_links", "benign_code_rename_locals"]
    change = batch("batch_on_a_generation", "Members replayed alone", members)
    monkeypatch.setattr("traceeval.mutation.catalog.BATCHES", [*BATCHES, change])
    made_from, materialize = [], mutation.materialize_variant

    # the members' copies only: culprits.member_replays imports it when called, check.py holds its own reference
    def member_copy(member, home, baseline):
        made_from.append(baseline)
        return materialize(member, home, baseline)

    monkeypatch.setattr(mutation, "materialize_variant", member_copy)
    check(change.id, daily.store, 0, "vllm")  # no budget: the replays alone, no model call
    assert made_from == [baseline_copy(resolve_history(daily.store))] * len(members)


def test_a_check_ended_by_a_test_with_no_outcome_unloads_the_changed_copy(daily, monkeypatch):
    from traceeval.experiment import check as check_module

    loaded, load = [], check_module.load_sut

    def load_and_keep(path):
        loaded.append(load(path))
        return loaded[-1]

    monkeypatch.setattr(check_module, "load_sut", load_and_keep)
    (daily.parent / "history/cassette.jsonl").write_text("")  # every test reaches the model,
    daily.behavior["mode"] = "infra"  # which never answers: the first test run gives no outcome
    with pytest.raises(check_module.NoOutcome):
        check_module.check(str(daily.source), daily.parent, 3, "vllm")
    name = loaded[0].name
    assert not [m for m in sys.modules if m == name or m.startswith(name + ".")]


@pytest.mark.parametrize("field", ["app", "catalog", "parent_identity", "serving", "max_calls"])
def test_refresh_rejects_check_evidence_from_another_version(daily, field):
    from traceeval.experiment.receipts import CheckRecorder

    path = daily.tmp / "check.json"
    recorder = CheckRecorder(daily.source, daily.parent, "vllm", "fixture-exact", path)
    recorder.receipt[field] = "different"
    module.atomic_json(path, recorder.receipt)
    with pytest.raises(ValueError, match=f"incompatible {field}"):
        daily.run(from_check=path)
    assert not (daily.store / "active.json").exists()


def test_transient_windows_lock_retries_atomic_publication(tmp_path, monkeypatch):
    from traceeval.experiment import generations

    replace = generations.os.replace
    calls = []

    def locked_once(source, destination):
        calls.append(True)
        if len(calls) == 1:
            raise PermissionError("temporary sharing violation")
        replace(source, destination)

    monkeypatch.setattr(generations.os, "replace", locked_once)
    generations.atomic_json(tmp_path / "pointer.json", {"complete": True})
    assert len(calls) == 2 and json.loads((tmp_path / "pointer.json").read_text())["complete"]


@pytest.mark.parametrize("after_response", [False, True])
def test_checkpoint_io_is_unresolved_instead_of_an_application_failure(daily, monkeypatch, after_response):
    write = module.atomic_json
    failed = []

    def locked(path, value):
        if (
            Path(path).parent.name == "attempts"
            and value.get("phase") == "audit"
            and value.get("state") == "in_flight"
            and (value.get("tokens", 0) > 0 if after_response else value.get("pending_request"))
            and not failed
        ):
            failed.append(True)
            raise PermissionError("persistent sharing violation")
        return write(path, value)

    monkeypatch.setattr(module, "atomic_json", locked)
    result = daily.run()
    assert result["status"] == "unresolved" and result["reason"] == "checkpoint_io"
    assert result["unknown_cost_attempts"] == 0
    assert (result["live_tokens"] > 0) == after_response
    assert resolve_history(daily.store) == daily.parent
    assert daily.run(resume=True, budget=3)["status"] == "complete"


def test_recorded_answers_cannot_masquerade_as_a_live_audit(daily):
    with pytest.raises(ValueError, match="live"):
        daily.run(backend="replay")
    assert not daily.store.exists()
