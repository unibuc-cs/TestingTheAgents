"""Keep follow-up recording behind complete agreeing controls and complete planned histories."""

import pytest

from scripts.analysis import gptoss_changes
from traceeval.experiment.generations import atomic_json


def test_missing_or_failed_controls_block_recording(tmp_path):
    evidence = tmp_path / "evidence.json"
    with pytest.raises(ValueError, match="successful repeatability"):
        gptoss_changes.inputs(tmp_path, evidence)
    atomic_json(tmp_path / "regression_plan.json", {})
    atomic_json(tmp_path / "repeatability_plan.json", {"tests": ["A"]})
    atomic_json(evidence, {"repeatable": False, "plan": {"tests": ["A"]}})
    with pytest.raises(ValueError, match="successful repeatability"):
        gptoss_changes.inputs(tmp_path, evidence)


def test_added_endpoint_cannot_use_disagreeing_audit(tmp_path):
    folder = tmp_path / "endpoint_audits/hpc"
    atomic_json(folder / "phase.json", {"completed_at": "done", "server_start": "start2"})
    atomic_json(folder / "result.json", {"agrees": False})
    with pytest.raises(ValueError, match="agreeing audit"):
        gptoss_changes.endpoint(tmp_path, "hpc", "start2")


def test_fmi0_requires_the_audited_restart_identity(tmp_path):
    atomic_json(tmp_path / "hardware.json", {"starts": [{"id": "start2"}]})
    atomic_json(tmp_path / "phases/restart/phase.json", {"server_start": "start2"})
    with pytest.raises(ValueError, match="audited second server start"):
        gptoss_changes.endpoint(tmp_path, "fmi0", "start1")


def test_incomplete_changes_cannot_be_published(tmp_path, monkeypatch):
    monkeypatch.setattr(gptoss_changes, "inputs", lambda *args: ({"changes": [{"id": "A"}]}, {}, None))
    with pytest.raises(ValueError, match="exactly the frozen changes"):
        gptoss_changes.finish(tmp_path, tmp_path / "evidence.json")


def test_new_request_variation_between_changes_is_visible(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    atomic_json(first / "observations/0.json", {"answers": {"shared": {"answer-a": [{}, 3]}}})
    atomic_json(
        second / "observations/0.json",
        {"answers": {"shared": {"answer-b": [{}, 3]}, "unique": {"answer-c": [{}, 1]}}},
    )
    result = gptoss_changes.answer_consistency([first, second])
    assert result["observations"] == 2
    assert result["unique_requests"] == 2
    assert result["varying_requests"] == ["shared"]
