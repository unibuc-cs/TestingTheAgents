"""Check a changed application by replaying saved answers, then running the tests that need new answers.

A failure can be confirmed by repetition and a failing batch can be reduced to a reproducing subset.
An early clean stop uses either a fixed risk threshold or a threshold calibrated by stopping.py;
only the calibrated rule has a miss-rate guarantee, subject to its exchangeability assumption.

Legacy histories must match the workspace application. Versioned histories use their sealed source snapshot
and require compatible serving metadata. Optional check receipts save covered observations for refresh;
diagnostic subset runs are kept separate. The command also reports coverage of the checked change."""

import json
import math
import random
import tempfile
import time
from pathlib import Path

from traceeval.catalog import load_catalog, load_properties
from traceeval.mutation import compute_changeset, get_mutation, materialize_variant
from traceeval.selection import SelectionContext, get_strategy
from traceeval.selection.adaptive_bayes import AdaptiveBayes
from traceeval.selection.base import ExecutionLog
from traceeval.sut import SUT_ROOT

from .coverage import (
    _components,
    affected_error_paths,
    affected_features,
    affected_properties,
    affected_workflows,
    change_coverage,
    enforce_floor_verdict,
    features,
    invoked,
    tools_called,
)
from .culprits import day_map, member_replays
from .generations import fresh_learning, resolve_history
from .history import History
from .isolation import failure_signature, isolate_failure
from .live import CaseRunner, confirm_case
from .manifest import baseline_copy, drift, load_manifest
from .replay_first import cassette_client, cassette_path, in_front, recording_engine, replay_suite, write_cassette
from .stopping import clean_threshold
from .sutloader import load_sut


def check(
    change: str,
    history_dir: Path,
    budget: float,
    backend: str,
    confirm: bool = False,
    miss_rate: float | None = None,
    floor: bool = False,
    isolate: bool = False,
    isolation_budget: float = 0.05,
    isolation_output: Path | None = None,
    check_evidence: Path | None = None,
    serving_id: str | None = None,
    strategy: str = "adaptive_bayes",
    no_early_stop: bool = False,
):
    """Check ``change``, a mutation id or the folder of a changed copy of ``traceeval/sut``, with a nominal
    ``budget`` fraction of the full suite's tokens; actual test cost and confirmation may overrun it.
    Prints the replay's result and each test as
    it runs, then the verdict and the change coverage; returns the execution log. With ``confirm`` a test that
    fails is run again before its failure ends the check. With ``miss_rate`` the clean verdict's threshold is set
    on the history's changes, for that miss rate at most. With ``floor`` no clean verdict is given before the
    coverage floor has run: the cheapest reached tests that cover every changed component and every affected
    mandatory property (``coverage.coverage_floor``). ``isolate`` diagnoses the first failing test of a named
    batch, with a separate ``isolation_budget`` fraction of the suite; ``isolation_output`` saves its evidence.
    ``no_early_stop`` disables clean-risk thresholds while retaining first-failure and budget stopping."""
    if not math.isfinite(isolation_budget) or isolation_budget < 0:
        raise ValueError("isolation_budget must be finite and nonnegative")
    if no_early_stop and miss_rate is not None:
        raise ValueError("choose either no_early_stop or miss_rate")
    method_class = type(get_strategy(strategy))
    if not issubclass(method_class, AdaptiveBayes):
        raise ValueError("check requires an adaptive Bayesian strategy")
    history_dir = resolve_history(history_dir)
    manifest = load_manifest(history_dir)
    if manifest.get("generation"):
        from .refresh import serving_identity

        if serving_identity(backend, manifest["serving"]["id"]) != manifest["serving"]:
            raise ValueError("check needs the baseline generation's model, judge and serving setup; refresh first")
    if isolate and (Path(change).is_dir() or not get_mutation(change).members):
        raise ValueError("--isolate needs a catalog batch with named members")
    # Legacy experiments are anchored to the workspace app. Generations are anchored to their immutable snapshot;
    # the catalog must still match because checks read its current test definitions.
    differs = drift(history_dir)
    if "catalog" in differs:
        raise SystemExit(f"{differs['catalog']}. Refresh the baseline before checking this catalog")
    if "app" in differs and not manifest.get("generation"):
        raise SystemExit(f"{differs['app']}. Record the history again: traceeval experiment --workdir <new folder>")
    original = baseline_copy(history_dir) if manifest.get("generation") else SUT_ROOT
    history = History.load(history_dir)
    catalog = {c.id: c for c in load_catalog()}
    cases = [catalog[t] for t in history.test_ids() if t in catalog]
    passes = {c.id: history.baseline_pass_rate(c.id) >= 0.5 for c in cases}
    # The answers of the original app. A Gemma recording made before cassettes were kept gets one now, from the
    # recorded answers at hand; without a cassette every test diverges, and the check runs as it would without replay.
    if not cassette_path(history_dir).exists() and recording_engine(history_dir) == "replay":
        write_cassette(history_dir, history.test_ids())
    client = cassette_client(history_dir, backend)
    # A mutation is applied to a fresh copy of the app in a temporary folder, removed at the end.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        members = []  # for a batch, the catalog changes it bundles: the method does not learn from them
        if Path(change).is_dir():
            sut_dir = Path(change)
            cs = compute_changeset(original, sut_dir, name=sut_dir.name)
        else:
            mutation = get_mutation(change)
            members = mutation.members
            sut_dir, cs = materialize_variant(mutation, Path(tmp), baseline=original)
        sut = load_sut(sut_dir)
        print(f"{cs.variant}: changed {', '.join(sorted(cs.ids())) or 'nothing but comments or formatting'}")

        # ---- phase 1, the replay: no model, a few seconds
        started = time.perf_counter()
        with in_front(backend, client, judge_too=True):
            replay = {r["test_id"]: r for r in replay_suite(sut, cases, client, backend, cs.variant)}
        replayed = frozenset(t for t, r in replay.items() if r["replayed"])
        diverged = [t for t in replay if t not in replayed]
        print(
            f"replay: {len(replayed)} of {len(replay)} tests replay to the end, for no tokens, in "
            f"{time.perf_counter() - started:.0f} s; {len(diverged)} diverge and need the model"
        )
        # a replayed test that passes on the original app and fails here: a regression, before any model call
        # (in the order of the suite: a set's own order differs from one process to the next)
        found = [t for t in replay if t in replayed and passes[t] and not replay[t]["passed"]]
        for t in found:
            print(f"  {t:22s} FAIL {','.join(replay[t]['failed_checks']):40s} replayed, no tokens", flush=True)
        # For a batch, each member replayed alone as well, still with no model: the day's map (``culprits.py``),
        # which tests each member reaches, and the members that reach none. A failure's suspects come from it.
        day = None
        if members:
            started = time.perf_counter()
            day = day_map(member_replays(members, cases, history_dir, backend, Path(tmp) / "members"), passes)
            _print_day(day, diverged, time.perf_counter() - started)

        # ---- phase 2, the diverged tests, live: the recorded answers stay in front of the model
        runner = CaseRunner(history_dir, backend, verbose=True)
        if check_evidence is not None:
            from .receipts import CheckRecorder

            runner = CheckRecorder(sut_dir, history_dir, backend, serving_id, check_evidence)
        failures = {}

        def oracle(test_id: str) -> tuple[bool, float]:
            """What the method is told about a test: the outcome of one run. With ``confirm`` a failure is not
            taken at its word: the test is run again, and a third time when the second run passes. Two failures
            of three are a failure; one that does not repeat counts as a pass. Every run made is paid for."""
            answer = confirm_case(
                lambda again: runner.once(sut, catalog[test_id], cs.variant, again),
                lambda rec: not rec["passed"],
                confirm=confirm,
            )
            if answer.matched is None:
                raise SystemExit(f"stopped: {answer.reason} while {test_id} ran; no verdict")
            if answer.matched:
                failures[test_id] = next(o.record for o in answer.observations if not o.record["passed"])
            return not answer.matched, answer.cost

        if found:
            log = ExecutionLog("replay", steps=[(t, False, 0.0) for t in found], stop_reason="regression")
        elif not diverged:
            log = ExecutionLog("replay", stop_reason="exhausted")
        else:
            # never learn from the change itself, nor from the members of a batch
            learn = history.training_variants(cs.variant, members)
            # The method reasons about the components of the change set. A change that reaches the model without
            # leaving one (a re-wrapped prompt, say) gives it nothing to reason about: the diverged tests then run
            # cheapest first.
            method = method_class() if cs.components else get_strategy("cheapest")
            if not cs.components:
                print("the change set is empty, yet tests diverge: they run cheapest first")
            elif manifest.get("generation") and (not fresh_learning(manifest) or miss_rate is None):
                print(
                    "new baseline: no calibrated early stop; run every reached test unless a failure or budget stops it"
                )
                learn = learn if fresh_learning(manifest) else []
                method = method_class(eps_clean=-math.inf, exhaustive=True, cover_floor=floor)
            elif no_early_stop:
                print("early clean stopping disabled; run every reached test unless a failure or budget stops it")
                method = method_class(eps_clean=-math.inf, exhaustive=True, cover_floor=floor)
            elif miss_rate is not None:
                # The clean threshold set on the recorded changes instead of the method's constant. The method
                # then learns from the half of them the threshold was not set on, and runs every reached test
                # unless the threshold stops it.
                tau, learn, basis = clean_threshold(history_dir, history, catalog, cs, miss_rate, learn, strategy)
                print(basis)
                method = method_class(eps_clean=tau, exhaustive=True, cover_floor=floor)
            elif floor:
                method = method_class(cover_floor=True)
            ctx = SelectionContext(
                change=cs,
                catalog=catalog,
                history=history,
                budget=budget * history.total_cost(),
                rng=random.Random(0),
                train_variants=learn,
                replayed=replayed,
                prefix={t: float(replay[t]["tokens"]) for t in diverged},
            )
            log = method.run(ctx, oracle)
            if floor:
                enforce_floor_verdict(ctx, log)
        sut.unload()

    failed = sorted({t for t, ok, _ in log.steps if not ok})
    # for a batch, the members that can make each failing test fail on their own, from the day's map
    suspected = {t: day["owners"].get(t, []) for t in failed} if day else {}
    # the diverged tests that could still tell something: they pass on the original app and were not run
    unrun = len([t for t in diverged if passes[t] and t not in log.executed])
    left = f" ({unrun} tests the change reaches were not run)" if unrun else ""
    if floor and log.stop_reason == "clean":
        left = f", after the coverage floor{left}"
    if found:
        verdict = f"REGRESSION: {', '.join(failed)} failed in the replay, before any model call"
    elif not diverged:
        verdict = "no regression: no test sends the model anything new, and none that passes on the original app fails"
    elif log.stop_reason == "regression":
        verdict = f"REGRESSION: {', '.join(failed)} failed"
    elif log.stop_reason == "exhausted":
        verdict = "no regression: every test the change reaches ran and passed"
    elif log.stop_reason == "clean" and miss_rate is not None:
        verdict = f"no regression: stopped at a miss rate of at most {miss_rate:.0%}{left}"
    elif log.stop_reason == "clean":
        verdict = f"no regression: the method is confident nothing broke{left}"
    else:
        verdict = f"no failure within the budget{left}"
    live = len(log.steps) if not found else 0  # the failures the replay found were not run
    share = log.cost / history.total_cost()
    spent = (
        f"{live} tests run with the model, {log.cost:,.0f} tokens ({share:.0%} of the suite), {runner.seconds:.0f} s"
    )
    if not manifest.get("generation"):
        spent += f" (the whole suite takes about {history.total_seconds():.0f} s, one test at a time)"
    p = f"; P(something broke) = {log.p_broken:.2f}" if log.p_broken is not None else ""
    print(f"{verdict}\n{spent}{p}")
    # The components the posterior holds responsible: for a batch of changes, which of them the failure points at.
    blamed = [f"{c} {pc:.2f}" for c, pc in (getattr(log, "blame", None) or []) if pc >= 0.2]
    if blamed:
        print("blamed: " + ", ".join(blamed[:6]))
    # the members that can make each failing test fail on their own; none means only the members together do
    for t, named in suspected.items():
        if named:
            print(f"suspects for {t} (the members whose own replay reaches it or fails it): {', '.join(named)}")
        else:
            print(f"no member reaches {t} on its own: the members make it fail only together")
    # the tests whose outcome on the changed app is now known: those run, and those that replayed and pass on the
    # original app (one that fails there checks nothing)
    known = log.executed + sorted(t for t in replayed if passes[t] and t not in log.executed)
    _print_coverage(cs, known, history, catalog)
    if isolate and failed:
        # Diagnose the first failed test. Detection and diagnosis have separate costs and verdicts.
        test = failed[0]
        target = failure_signature(replay[test] if test in found else failures[test])
        diagnosis = isolate_failure(
            members,
            suspected[test],
            catalog[test],
            target,
            history_dir,
            backend,
            isolation_budget * history.total_cost(),
            confirm=confirm,
            batch_id=cs.variant,
            verbose=True,
        )
        log.isolation = diagnosis.to_dict()
        print(
            f"isolation: {diagnosis.status}: {', '.join(diagnosis.members)}"
            f"{'; ' + diagnosis.reason if diagnosis.reason else ''}; {diagnosis.tokens:,.0f} extra tokens"
        )
        if isolation_output is not None:
            isolation_output = Path(isolation_output)
            isolation_output.parent.mkdir(parents=True, exist_ok=True)
            isolation_output.write_text(json.dumps(log.isolation, indent=2) + "\n", encoding="utf-8")
    return log


def _print_day(day: dict, diverged: list[str], seconds: float):
    """The day's map of a batch (``culprits.day_map``): what each member reaches on its own, the members settled
    with no model, and how many members reach each test the batch reaches."""
    print(f"members, each replayed alone (no model, {seconds:.0f} s):")
    for m, tests in day["reached"].items():
        broken = day["broken"][m]
        what = f"reaches {len(tests)} tests" if tests else "reaches no test"
        if broken:
            what += f", fails {len(broken)} in the replay that pass on the original app: {', '.join(broken)}"
        elif not tests:
            what += ": settled, the tests cannot tell it from the original app"
        print(f"  {m:40s} {what}")
    # each test the batch reaches, by how many members reach it alone: one names its culprit if it fails
    counts = [len(day["owners"].get(t, [])) for t in diverged]
    print(
        f"of the {len(diverged)} tests the batch reaches: {counts.count(1)} reached by one member, "
        f"{sum(c > 1 for c in counts)} by several, {counts.count(0)} by none alone"
    )


def _print_coverage(cs, executed, history, catalog):
    """The change coverage of ``executed``, the tests whose outcome on the changed app is known, and what of the
    change they left out: the affected properties none of them checks, the affected workflows and features none of
    them ran, and the refusals in the changed code none of them reached."""
    props = load_properties()
    affected = affected_properties(cs, history, catalog, props)
    workflows = affected_workflows(cs, history, catalog)
    cov = change_coverage(cs, executed, history, catalog, props, affected, workflows)
    parts = []
    if cov["component_coverage"] is not None:
        parts.append(f"{cov['component_coverage']:.0%} of the changed components exercised")
    if cov["affected_property_coverage"] is not None:
        parts.append(f"{cov['affected_property_coverage']:.0%} of the {len(affected)} affected properties checked")
    if cov["affected_workflow_coverage"] is not None:
        parts.append(f"{cov['affected_workflow_coverage']:.0%} of the {len(workflows)} affected workflows run")
    feats, paths = affected_features(cs), affected_error_paths(cs)
    if cov["affected_feature_coverage"] is not None:
        parts.append(f"{cov['affected_feature_coverage']:.0%} of the {len(feats)} affected features reached")
    if cov["error_path_coverage"] is not None:
        parts.append(f"{cov['error_path_coverage']:.0%} of the {len(paths)} refusals in the changed code reached")
    if parts:
        print("coverage: " + ", ".join(parts))
    # what the executed tests invoked on the original app, out of what the application has
    deps = set().union(*(invoked(history, t) for t in executed)) if executed else set()
    counts = [
        f"{sum(f'{dim}:{n}' in deps for n in names)} of {len(names)} {dim}s"
        for dim, names in _components(SUT_ROOT).items()
        if dim != "config"
    ]
    reached_features = sum(bool(f.tool_ids() & deps) for f in features().values())
    print(f"invoked: {', '.join(counts)}, {reached_features} of {len(features())} features")
    checked = {p for t in executed for p in catalog[t].properties}
    missing = [p + (" (mandatory)" if props[p].mandatory else "") for p in sorted(affected - checked)]
    if missing:
        print("not checked: " + ", ".join(missing))
    ran = {catalog[t].workflow for t in executed if catalog[t].workflow}
    if workflows - ran:
        print("workflows not run: " + ", ".join(sorted(workflows - ran)))
    called = tools_called(history, executed)
    unreached = sorted(features()[f].name for f in feats if not features()[f].tool_ids() & called)
    if unreached:
        print("features not reached: " + "; ".join(unreached))
    deps = set().union(*(history.deps(t) for t in executed)) if executed else set()
    missed = [str(p) for p in paths if not p.reached(deps)]
    if missed:
        print("refusals in the changed code not reached: " + "; ".join(missed))
