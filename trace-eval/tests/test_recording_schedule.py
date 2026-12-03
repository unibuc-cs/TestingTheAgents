"""Keep resumed GPU work disjoint while preserving every completed case."""

import hashlib
import json

import pytest

from scripts.analysis.scalability_live import scheduled_jobs


def frozen_schedule(tmp_path):
    plan = tmp_path / "plan.json"
    plan.write_text("frozen plan")
    jobs = [("batch", str(i), "record") for i in range(9)]
    schedule = {
        "model": "qwen",
        "plan": hashlib.sha256(plan.read_bytes()).hexdigest(),
        "round": 1,
        "completed": jobs[:3],
        "workers": [jobs[3 + i :: 4] for i in range(4)],
    }
    path = tmp_path / "schedule.json"
    path.write_text(json.dumps(schedule))
    return plan, jobs, schedule, path


def test_remaining_schedule_preserves_complete_cases_and_assigns_each_other_once(tmp_path):
    plan, jobs, _, path = frozen_schedule(tmp_path)
    assigned = []
    for shard in range(4):
        selected, worker, stamp = scheduled_jobs(jobs, plan, "qwen", shard, 4, path)
        assigned.extend(selected)
        assert worker == f"worker-r1-{shard}"
        assert stamp["schedule_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
        assert selected == jobs[3 + shard :: 4]
    assert len(assigned) == len(set(assigned)) == 6
    assert set(assigned).isdisjoint(jobs[:3])
    assert set(assigned) | set(jobs[:3]) == set(jobs)


@pytest.mark.parametrize("corruption", ["duplicate", "missing", "wrong_plan", "wrong_model"])
def test_schedule_rejects_ambiguous_or_foreign_work(tmp_path, corruption):
    plan, jobs, schedule, path = frozen_schedule(tmp_path)
    if corruption == "duplicate":
        schedule["workers"][0].append(jobs[0])
    elif corruption == "missing":
        schedule["workers"][0].pop()
    elif corruption == "wrong_plan":
        schedule["plan"] = "different"
    else:
        schedule["model"] = "gemma"
    path.write_text(json.dumps(schedule))
    with pytest.raises(ValueError):
        scheduled_jobs(jobs, plan, "qwen", 0, 4, path)


def test_original_sharding_is_unchanged(tmp_path):
    jobs = [("batch", str(i), "audit") for i in range(9)]
    for shard in (0, 1):
        selected, worker, stamp = scheduled_jobs(jobs, tmp_path / "unused", "gemma", shard, 2)
        assert (selected, worker, stamp) == (jobs[shard::2], f"worker{shard}", {})
