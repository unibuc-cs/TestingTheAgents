"""Protect the stopping study's source split, frozen fitting evidence and concurrent-serving qualification."""

import hashlib
import json
from types import SimpleNamespace

import pytest

from scripts.analysis import gptoss_stopping as study
from scripts.analysis.repeatability import summarize
from scripts.analysis.scalability_evaluate import confirmed_oracle, load_batches
from traceeval.experiment.generations import atomic_json, file_digest, read_json
from traceeval.experiment.manifest import tree_digest


def test_batch_calibration_excludes_a_change_already_detected_by_replay(tmp_path):
    from traceeval.experiment.stopping import stop_values

    parent = tmp_path / "reference"
    records = [{"test_id": "once-passing", "passed": True}, {"test_id": "already-failing", "passed": False}]
    (parent / "history").mkdir(parents=True)
    (parent / "history/baseline.jsonl").write_text("\n".join(map(json.dumps, records)), encoding="utf-8")
    atomic_json(tmp_path / "plan.json", {"cases": [{"id": "change", "members": []}]})
    atomic_json(tmp_path / "gptoss/inputs.json", {"parent": str(parent)})
    atomic_json(tmp_path / "sources/change/changeset.json", {"variant": "change", "files": [], "components": []})
    atomic_json(
        tmp_path / "gptoss/replays/change.json",
        [{**r, "variant": "change", "replayed": True, "passed": False} for r in records],
    )
    history, replays, catalog, *_ = load_batches(tmp_path, "gptoss")
    assert replays.new_failures("change") == ["once-passing"]
    assert stop_values(history, replays, catalog, [], ["change"]) == {}


@pytest.mark.parametrize("case", ["approved", "baseline_passed", "wrong_hash", "no_receipt", "absent_checkpoint"])
def test_missing_workflow_requires_its_baseline_failure_and_exact_checkpoint(tmp_path, case):
    parent = tmp_path / "reference"
    records = [{"test_id": "eligible", "passed": True}, {"test_id": "workflow", "passed": case == "baseline_passed"}]
    (parent / "history").mkdir(parents=True)
    (parent / "history/baseline.jsonl").write_text("\n".join(map(json.dumps, records)), encoding="utf-8")
    atomic_json(tmp_path / "plan.json", {"cases": [{"id": "change", "members": []}]})
    atomic_json(tmp_path / "gptoss/inputs.json", {"parent": str(parent)})
    atomic_json(tmp_path / "sources/change/changeset.json", {"variant": "change", "files": [], "components": []})
    atomic_json(
        tmp_path / "gptoss/replays/change.json",
        [{**r, "variant": "change", "replayed": r["test_id"] == "eligible"} for r in records],
    )
    path = tmp_path / "gptoss/worker0/cases/workflow.json"
    atomic_json(
        path, {"variant": "change", "test": "workflow", "phase": "record", "observations": [], "complete": False}
    )
    allowed = (
        {}
        if case == "no_receipt"
        else {("change", "workflow"): "different" if case == "wrong_hash" else file_digest(path)}
    )
    if case == "absent_checkpoint":
        path.unlink()
    if case != "approved":
        with pytest.raises(ValueError):
            load_batches(tmp_path, "gptoss", unavailable=allowed)
        return
    history, *_ = load_batches(tmp_path, "gptoss", unavailable=allowed)
    assert history.missing("change") == {"workflow"} and "workflow" not in history.variants["change"]
    assert not history.revealing_tests("change")


def test_report_distinguishes_budget_limits_from_clean_stops_and_suite_completion():
    rows = [
        {"variant": "missed", "is_regression": True, "detected": False, "verdict": "clean", "reason": "clean"},
        {
            "variant": "unfinished",
            "is_regression": True,
            "detected": False,
            "verdict": "inconclusive",
            "reason": "budget",
        },
        {"variant": "passing", "is_regression": False, "detected": False, "verdict": "clean", "reason": "exhausted"},
    ]
    rows.append({**rows[1], "variant": "none-affordable", "reason": "uninformative"})
    measured = study.aggregate(
        [
            {**row, "budget": 0.1, "tokens": n, "cost_fraction": n / 100}
            for row, n in zip(rows, (2, 5, 11, 6), strict=True)
        ]
    )
    assert measured["false_clean"] == ["missed"]
    assert measured["budget_exhausted"] == measured["inconclusive"] == 2
    assert measured["mean_live_tokens"] == 6


@pytest.mark.parametrize(
    ("passes", "live_costs", "expected"),
    [
        ([True, True], [40, 60], (True, 40)),
        ([False, False], [40, 60], (False, 100)),
        ([False, True, True], [40, 60, 20], (True, 120)),
        ([False, True, False], [40, 60, 20], (False, 120)),
    ],
)
def test_policy_cost_counts_only_live_requests_and_required_confirmation(passes, live_costs, expected):
    runs = [
        {"passed": passed, "live_tokens": cost, "tokens": 1000, "cassette": {"known_tokens": 500}}
        for passed, cost in zip(passes, live_costs, strict=True)
    ]
    history = SimpleNamespace(variants={"change": {"test": SimpleNamespace(valid_runs=runs)}})
    assert confirmed_oracle(history, "change", {"test": 300})("test") == expected


def test_source_assignment_is_fixed_without_outcome_labels():
    pool = [{"id": f"{kind}-{i}", "kind": kind} for kind in ("a", "b", "c") for i in range(12)]
    first = study.assign(pool, (3, 6, 6), 13)
    relabelled = [{**p, "passed": False} for p in reversed(pool)]
    second = study.assign(relabelled, (3, 6, 6), 13)
    assert [(r["id"], r["role"]) for r in first] == [(r["id"], r["role"]) for r in second]
    sets = [{r["id"] for r in first if r["role"] == role} for role in study.ROLES]
    assert [len(s) for s in sets] == [3, 6, 6]
    assert len(set.union(*sets)) == 15
    assert {kind: sum(r["kind"] == kind for r in first) for kind in ("a", "b", "c")} == {"a": 5, "b": 5, "c": 5}


@pytest.mark.parametrize("corruption", ["policy", "membership_hash", "workers"])
def test_execution_amendment_preserves_the_original_experiment(tmp_path, monkeypatch, corruption):
    monkeypatch.setattr(study, "selection_digest", lambda: "selection")
    monkeypatch.setattr(study, "catalog_digest", lambda: "catalog")
    original = {
        "selection": "selection",
        "catalog": "catalog",
        "cases": [],
        "counts": {},
        "excluded_previous_sources": [],
        "parallel_workers": 4,
        "alpha": 0.1,
    }
    atomic_json(tmp_path / "plan.initial.json", original)
    amended = {
        **original,
        "parallel_workers": 16,
        "execution_amendment": {
            "previous_plan": file_digest(tmp_path / "plan.initial.json"),
            "source_membership": hashlib.sha256(json.dumps([], sort_keys=True).encode()).hexdigest(),
            "previous_workers": 4,
            "workers": 16,
        },
    }
    atomic_json(tmp_path / "plan.json", amended)
    assert study.verify_plan(tmp_path) == amended
    if corruption == "policy":
        amended["alpha"] = 0.2
    elif corruption == "membership_hash":
        amended["execution_amendment"]["source_membership"] = "changed"
    else:
        amended["parallel_workers"] = 8
    atomic_json(tmp_path / "plan.json", amended)
    with pytest.raises(ValueError, match="execution amendment"):
        study.verify_plan(tmp_path)


@pytest.mark.parametrize("corruption", ["alias", "historical", "edited"])
def test_frozen_sources_cannot_be_duplicated_reused_or_edited(tmp_path, monkeypatch, corruption):
    monkeypatch.setattr(study, "selection_digest", lambda: "selection")
    monkeypatch.setattr(study, "catalog_digest", lambda: "catalog")
    cases = []
    for index, role in enumerate(study.ROLES):
        source = tmp_path / "sources" / role / "sut"
        source.mkdir(parents=True)
        (source / "app.py").write_text(f"VALUE = {index}\n", encoding="utf-8")
        cases.append({"id": role, "source": tree_digest(source), "role": role, "stratum": "code"})
    plan = {
        "selection": "selection",
        "catalog": "catalog",
        "cases": cases,
        "excluded_previous_sources": [],
        "counts": {"code": [1, 1, 1]},
    }
    atomic_json(tmp_path / "plan.json", plan)
    assert study.verify_plan(tmp_path) == plan
    if corruption == "alias":
        plan["cases"][1]["source"] = plan["cases"][0]["source"]
    elif corruption == "historical":
        plan["excluded_previous_sources"] = [plan["cases"][0]["source"]]
    else:
        (tmp_path / "sources/learning/sut/app.py").write_text("VALUE = 99\n", encoding="utf-8")
    atomic_json(tmp_path / "plan.json", plan)
    with pytest.raises(ValueError):
        study.verify_plan(tmp_path)


def fitting_files(root):
    cases = [{"id": role, "role": role} for role in study.ROLES]
    atomic_json(root / "plan.json", {"cases": cases})
    for path in ("gptoss/inputs.json", "reference_binding.json", "parallel_audit.json"):
        atomic_json(root / path, {})
    atomic_json(root / "reference_binding.json", {"endpoints": {"fmi0": {}}})
    for case in cases:
        atomic_json(root / "gptoss/replays" / f"{case['id']}.json", [])
    for roles in (["learning", "calibration"], ["evaluation"]):
        worker = root / "gptoss" / ("worker-" + roles[0])
        atomic_json(worker / "meta.json", {"roles": roles})
        atomic_json(worker / "cases/a.json", {"outcome": True})
        atomic_json(worker / "attempts/a.json", {"paid_tokens": 30})
    return root


def test_fitting_identity_excludes_heldout_evidence_but_retains_paid_attempts(tmp_path):
    root = fitting_files(tmp_path)
    before = study.data_identity(root, {"learning", "calibration"})
    atomic_json(root / "gptoss/worker-evaluation/cases/a.json", {"outcome": False})
    atomic_json(root / "gptoss/replays/evaluation.json", [{"passed": False}])
    assert study.data_identity(root, {"learning", "calibration"}) == before
    atomic_json(root / "gptoss/worker-learning/attempts/a.json", {"paid_tokens": 31})
    assert study.data_identity(root, {"learning", "calibration"}) != before


def test_fitting_freeze_binds_the_amendment_before_any_heldout_receipt(tmp_path):
    root = fitting_files(tmp_path)
    roles = {"learning", "calibration"}
    original = study.data_identity(root, roles)
    atomic_json(root / "fitting_exception.json", {"calibration_missing": ["baseline-failing workflow"]})
    amended = study.data_identity(root, roles)
    assert amended != original
    before_evaluation_receipt = study.data_identity(root, set(study.ROLES))
    atomic_json(root / "evaluation_exception.json", {"missing": []})
    assert study.data_identity(root, roles) == amended
    assert study.data_identity(root, set(study.ROLES)) != before_evaluation_receipt


def test_evaluation_requires_present_unchanged_fitting_evidence(tmp_path):
    root = fitting_files(tmp_path)
    with pytest.raises(ValueError, match="freeze calibration"):
        study.frozen_calibration(root)
    frozen = {
        "plan": file_digest(root / "plan.json"),
        "binding": file_digest(root / "reference_binding.json"),
        "data": study.data_identity(root, {"learning", "calibration"}),
    }
    atomic_json(root / "calibration.json", frozen)
    assert study.frozen_calibration(root) == frozen
    atomic_json(root / "gptoss/worker-learning/cases/a.json", {"outcome": False})
    with pytest.raises(ValueError, match="evidence changed"):
        study.frozen_calibration(root)


def parallel_audits(root, monkeypatch, workers=4, endpoints=1):
    parent = root / "reference"
    tests = [f"t{i}" for i in range(2 * workers)]
    plan = {"parallel_workers": workers * endpoints}
    atomic_json(root / "plan.json", plan)
    monkeypatch.setattr(study, "verify_plan", lambda _: plan)
    atomic_json(
        root / "reference_binding.json",
        {
            "parent": str(parent),
            "server_start": "start",
            "identity": {"cassette": "cassette"},
            "endpoints": {
                name: {
                    "server_start": "start" if name == "fmi0" else "hpc-start",
                    "shards": list(range(index * workers, (index + 1) * workers)),
                }
                for index, name in enumerate(("fmi0", "hpc")[:endpoints])
            },
        },
    )
    atomic_json(parent / "repeatability_plan.json", {"tests": tests})
    (parent / "server").mkdir()
    (parent / "server/parallel-full.log").write_text(f"Running: {workers} reqs, Waiting: 0 reqs", encoding="utf-8")
    for worker in range(workers):
        folder = parent / "endpoint_audits" / f"parallel_{worker}"
        selected = tests[worker::workers]
        atomic_json(folder / "hardware.json", {"start": "start"})
        observations = []
        for test in selected:
            for rep in range(3):
                row = {
                    "record": {
                        "test_id": test,
                        "rep": rep,
                        "passed": True,
                        "classification": "PASS",
                        "failed_checks": [],
                        "live_tokens": 10,
                    },
                    "reason": None,
                    "pending_request": False,
                    "comparison": {"requests": 1, "known": 1, "differ": 0},
                }
                atomic_json(folder / "observations" / f"{test}-{rep}.json", row)
                observations.append(row)
        result = {**summarize(observations, selected, 3), "agrees": True}
        atomic_json(folder / "result.json", result)
        atomic_json(
            folder / "phase.json",
            {
                "tests": selected,
                "server_start": "start",
                "reference": "cassette",
                "reps": 3,
                "plan": file_digest(parent / "repeatability_plan.json"),
                "hardware": file_digest(folder / "hardware.json"),
                "result": file_digest(folder / "result.json"),
                "started_at": f"2026-01-01T00:00:{worker:02d}+00:00",
                "completed_at": "2026-01-01T00:01:00+00:00",
            },
        )
    return parent


def test_two_endpoints_require_separate_qualifications_and_assigned_shards(tmp_path, monkeypatch):
    import shutil

    parent = parallel_audits(tmp_path, monkeypatch, workers=8, endpoints=2)
    for worker in range(8):
        folder = parent / "endpoint_audits" / f"hpc_parallel_{worker}"
        shutil.copytree(parent / "endpoint_audits" / f"parallel_{worker}", folder)
        state = read_json(folder / "phase.json")
        state["server_start"] = "hpc-start"
        atomic_json(folder / "phase.json", state)
    shutil.copyfile(parent / "server/parallel-full.log", parent / "server/hpc-parallel-full.log")
    study.qualify_parallel(tmp_path)
    study.qualify_parallel(tmp_path, "hpc")
    binding = read_json(tmp_path / "reference_binding.json")
    assert study.qualified_endpoint(tmp_path, binding, "start", 0)["endpoint"] == "fmi0"
    assert study.qualified_endpoint(tmp_path, binding, "hpc-start", 15)["endpoint"] == "hpc"
    for start, shard in (("start", 8), ("hpc-start", 7), ("new-start", 0)):
        with pytest.raises(ValueError, match="assigned to this shard"):
            study.qualified_endpoint(tmp_path, binding, start, shard)
    audit = read_json(tmp_path / "hpc_parallel_audit.json")
    audit["binding"] = "another binding"
    atomic_json(tmp_path / "hpc_parallel_audit.json", audit)
    with pytest.raises(ValueError, match="qualification changed"):
        study.qualified_endpoint(tmp_path, binding, "hpc-start", 8)


@pytest.mark.parametrize("workers", [4, 16])
def test_parallel_qualification_requires_exact_observations_and_overlapping_load(tmp_path, monkeypatch, workers):
    parallel_audits(tmp_path, monkeypatch, workers)
    study.qualify_parallel(tmp_path)
    assert read_json(tmp_path / "parallel_audit.json")["max_running_requests"] == workers


@pytest.mark.parametrize("corruption", ["observations", "subset", "result", "sequential", "underloaded"])
def test_parallel_qualification_rejects_incompatible_audits(tmp_path, monkeypatch, corruption):
    parent = parallel_audits(tmp_path, monkeypatch)
    folder = parent / "endpoint_audits/parallel_0"
    if corruption == "observations":
        path = folder / "observations/t0-0.json"
        row = read_json(path)
        row["record"]["passed"] = False
        atomic_json(path, row)
    elif corruption == "subset":
        path = folder / "phase.json"
        row = read_json(path)
        row["tests"] = ["t1", "t5"]
        atomic_json(path, row)
    elif corruption == "result":
        path = folder / "result.json"
        row = read_json(path)
        row["agrees"] = False
        atomic_json(path, row)
    elif corruption == "sequential":
        (parent / "server/parallel-full.log").write_text("Running: 1 reqs", encoding="utf-8")
    else:
        (parent / "server/parallel-full.log").write_text("Running: 2 reqs", encoding="utf-8")
    with pytest.raises(ValueError):
        study.qualify_parallel(tmp_path)
    assert not (tmp_path / "parallel_audit.json").exists()
