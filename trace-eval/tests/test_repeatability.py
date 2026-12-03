"""Protect repeatability comparisons from invalid labels, missing runs and mixed server starts."""

import pytest

from scripts.analysis.repeatability import summarize, validate_phase


def observation(test, rep, passed, reason=None):
    return {
        "record": {
            "test_id": test,
            "rep": rep,
            "passed": passed,
            "live_tokens": 10,
            "classification": "PASS" if passed else "AGENT_FAILURE",
            "failed_checks": [],
        },
        "reason": reason,
        "pending_request": False,
        "comparison": {"requests": 2, "known": 1, "known_tokens": 5, "differ": int(not passed)},
    }


def test_invalid_observation_cannot_produce_a_majority_label():
    rows = [observation("A", i, True, "infrastructure" if i == 2 else None) for i in range(3)]
    result = summarize(rows, ["A"], 3)
    assert result["labels"] == {}
    assert result["invalid"] == ["A"]
    assert result["valid"] == 2
    assert result["paid_tokens"] == 30


def test_majority_does_not_hide_within_phase_variation_or_request_differences():
    rows = [observation("A", i, passed) for i, passed in enumerate([True, False, True])]
    result = summarize(rows, ["A"], 3)
    assert result["labels"] == {"A": True}
    assert result["unstable"] == ["A"]
    assert result["comparison"]["differ"] == 1
    assert result["comparison"]["requests"] - result["comparison"]["known"] == 3


def test_equal_pass_fail_does_not_hide_different_failure_outcomes():
    rows = [observation("A", i, False) for i in range(3)]
    rows[2]["record"]["classification"] = "TOOL_ERROR"
    result = summarize(rows, ["A"], 3)
    assert result["unstable"] == []
    assert result["varying_outcomes"] == ["A"]
    assert result["outcomes"] == {"A": None}


@pytest.mark.parametrize("bad", ["missing", "duplicate", "unexpected"])
def test_observation_partition_is_exact(bad):
    rows = [observation("A", i, True) for i in range(3)]
    if bad == "missing":
        rows.pop()
    elif bad == "duplicate":
        rows.append(rows[0])
    else:
        rows[-1] = observation("B", 2, True)
    with pytest.raises(ValueError):
        summarize(rows, ["A"], 3)


def test_restart_identity_and_phase_order_are_enforced():
    previous = {"baseline": {"server_start": "pid1-time1", "completed_at": "done"}}
    validate_phase("same_start", "pid1-time1", previous)
    with pytest.raises(ValueError, match="identity"):
        validate_phase("same_start", "pid2-time2", previous)
    with pytest.raises(ValueError, match="identity"):
        validate_phase("restart", "pid1-time1", previous)
    with pytest.raises(ValueError, match="must finish"):
        validate_phase("restart", "pid2-time2", previous)
    previous["same_start"] = {"server_start": "pid1-time1", "completed_at": "done"}
    validate_phase("restart", "pid2-time2", previous)


@pytest.mark.parametrize("subset", [[], ["A", "A"], ["missing"]])
def test_audit_rejects_bad_subsets_before_contacting_the_model(tmp_path, monkeypatch, subset):
    from scripts.analysis import repeatability
    from traceeval.experiment.generations import atomic_json

    atomic_json(tmp_path / "repeatability_plan.json", {"tests": ["A", "B"]})
    monkeypatch.setattr(repeatability, "configure", lambda _: None)
    with pytest.raises(ValueError, match="distinct members"):
        repeatability.audit_endpoint(tmp_path, "audit", "start", "http://unused", subset)
