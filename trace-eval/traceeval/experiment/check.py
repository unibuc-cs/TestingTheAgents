"""Check a changed copy of the app in two phases: replay every test against the original app's answers (the
recording's cassette), with no model, then run with the model the tests the change reaches.

A check ends at the first failure (a regression), when every reached test has passed (clean), or at the budget
(inconclusive): by default it never stops early with a clean verdict. ``--miss-rate`` opts into an early clean
stop, at a threshold set by stopping.py; its bound on missed regressions holds only if the next regression is like
the recorded ones (exchangeable). ``--keep-going`` runs the other reached tests after the first failure, to list
every failure; the first failure still gives the verdict. ``--confirm`` runs a failing test again before its
failure counts. ``--isolate`` looks for the members of a failing batch that reproduce its first failure: one
member, or a combination of them (isolation.py).

A legacy recording must match the app in traceeval/sut; a generation (refresh.py) is checked against its own
sealed copy of the app, and needs the model, judge and serving setup it was recorded with. ``--check-evidence``
saves the check's live runs as a receipt a later refresh can reuse (receipts.py); the runs of ``--isolate`` are
not saved. The check ends with the change coverage of the tests it ran or replayed (coverage.py)."""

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


class NoOutcome(SystemExit):
    """Raised when a test gives no outcome: its run hit a limit (``live.RunLimit``), or was invalid twice in a row
    (INFRA_INVALID: the environment failed or, with the replay backend, the recorded answers lack a request).
    Before the first failure it ends the check with no verdict; after it (``keep_going``) it only ends the list."""

    def __init__(self, test_id: str, reason: str):
        super().__init__(f"stopped: {reason} while {test_id} ran; no verdict")
        self.test_id, self.reason = test_id, reason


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
    keep_going: bool = False,
):
    """Check ``change``, a catalog change (a mutation or a batch) by id or the folder of a changed copy of the app,
    with ``budget`` a share of the full suite's tokens. A test runs only if its expected cost fits in what is left
    of the budget, so the tokens spent, confirmation runs included, can exceed it. Prints the replay's result and
    each test as it runs, then the verdict and the change coverage; returns the execution log.

    - ``confirm``: a failing test is run again before its failure counts (``oracle``).
    - ``miss_rate``: without it, every reached test runs unless a failure or the budget ends the check first. With
      it, the check may also end early as clean, at a threshold set on the recording's changes so as to miss at
      most that share of the regressions like them (``stopping.clean_threshold``).
    - ``floor``: no early clean verdict before the coverage floor has run: the cheapest reached tests that cover
      every changed component and every affected mandatory property (``coverage.coverage_floor``).
    - ``keep_going``: the first failure gives the verdict but does not end the check: the reached tests not run
      yet run too (``_keep_going``), and the verdict lists every failure.
    - ``isolate``: for a catalog batch, look for the members that reproduce its first failure
      (``isolation.isolate_failure``), with a separate ``isolation_budget`` share of the suite's tokens;
      ``isolation_output`` saves the diagnosis.
    - ``check_evidence``: save the live runs, with the serving setup ``serving_id`` names, as a receipt a later
      refresh can reuse (``receipts.CheckRecorder``).
    - ``strategy``: the method that orders the reached tests, an ``AdaptiveBayes``."""
    if not math.isfinite(isolation_budget) or isolation_budget < 0:
        raise ValueError("isolation_budget must be finite and nonnegative")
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
    # A legacy recording must match the app in traceeval/sut; a generation has its own sealed copy of the app.
    # Both must match the catalog: the check reads its current test definitions.
    differs = drift(history_dir)
    if "catalog" in differs:
        raise SystemExit(f"{differs['catalog']}. Refresh the baseline before checking this catalog")
    if "app" in differs and not manifest.get("generation"):
        raise SystemExit(f"{differs['app']}. Record the history again: traceeval experiment --workdir <new folder>")
    # the original app the change is compared with: the generation's sealed copy, or traceeval/sut
    original = baseline_copy(history_dir) if manifest.get("generation") else SUT_ROOT
    history = History.load(history_dir)
    catalog = {c.id: c for c in load_catalog()}
    cases = [catalog[t] for t in history.test_ids() if t in catalog]
    # whether each test passes on the original app (in at least half of its recorded runs)
    passes = {c.id: history.baseline_pass_rate(c.id) >= 0.5 for c in cases}
    # The original app's answers, the recording's cassette. A Gemma recording made before cassettes were kept gets
    # one now, from the recorded answers at hand (``write_cassette``). Without a cassette every test diverges, and
    # the check runs as it would without replay.
    if not cassette_path(history_dir).exists() and recording_engine(history_dir) == "replay":
        write_cassette(history_dir, history.test_ids())
    client = cassette_client(history_dir, backend)
    # A catalog change is applied to a fresh copy of the original app, in a temporary folder removed at the end; a
    # folder given as the change is used as it is.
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
        try:
            print(f"{cs.variant}: changed {', '.join(sorted(cs.ids())) or 'nothing but comments or formatting'}")

            # ---- phase 1, the replay: every test against the cassette, with no model, in a few seconds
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
            # For a batch (a day's changes), each member is also applied alone to a copy of the same original app
            # and replayed, still with no model: the day's map (``culprits.day_map``), the tests each member reaches or
            # breaks on its own and the members that do neither. A failure's suspects come from it.
            day = None
            if members:
                started = time.perf_counter()
                member_rows = member_replays(members, cases, history_dir, backend, Path(tmp) / "members", original)
                day = day_map(member_rows, passes)
                _print_day(day, diverged, time.perf_counter() - started)

            # ---- phase 2, the diverged tests, live: the cassette still answers every request it holds, for no tokens,
            # and the model answers the rest
            runner = CaseRunner(history_dir, backend, verbose=True)
            # with ``check_evidence``, a runner that also saves each live run in a receipt for a later refresh
            if check_evidence is not None:
                from .receipts import CheckRecorder

                runner = CheckRecorder(sut_dir, history_dir, backend, serving_id, check_evidence)
            failures = {}  # test id -> its failing run's record, whose failure ``isolate`` reproduces

            def oracle(test_id: str) -> tuple[bool, float]:
                """What the method is told about a test: whether it passed, and the tokens spent. With ``confirm`` a
                failure is not taken at its word: the test runs again, and a third time when the second run passes; two
                failures make a failure, and one that does not repeat counts as a pass. Every run made is paid for. A
                test with no outcome raises ``NoOutcome``."""
                answer = confirm_case(
                    lambda again: runner.once(sut, catalog[test_id], cs.variant, again),
                    lambda rec: not rec["passed"],
                    confirm=confirm,
                )
                if answer.matched is None:
                    raise NoOutcome(test_id, answer.reason)
                if answer.matched:
                    failures[test_id] = next(o.record for o in answer.observations if not o.record["passed"])
                return not answer.matched, answer.cost

            # What the method is given: the change set, the catalog, the recording, the budget in tokens, and what the
            # replay settled: the tests it ran to the end, and the tokens each diverged test replays before diverging.
            ctx = SelectionContext(
                change=cs,
                catalog=catalog,
                history=history,
                budget=budget * history.total_cost(),
                rng=random.Random(0),
                replayed=replayed,
                prefix={t: float(replay[t]["tokens"]) for t in diverged},
            )
            # the replay alone gives the verdict when it found a failure, or when no test diverges
            if found:
                log = ExecutionLog("replay", steps=[(t, False, 0.0) for t in found], stop_reason="regression")
            elif not diverged:
                log = ExecutionLog("replay", stop_reason="exhausted")
            else:
                # never learn from the change itself, nor from the members of a batch
                learn = history.training_variants(cs.variant, members)
                if not cs.components:
                    # The method reasons about the components of the change set. A change that reaches the model while
                    # its change set is empty gives it nothing to reason about.
                    print("the change set is empty, yet tests diverge: they run cheapest first")
                    method = get_strategy("cheapest")
                elif miss_rate is None:
                    # The default: no early clean stop (a threshold of minus infinity). The method only orders the
                    # reached tests; the check ends at a failure, when all have passed, or at the budget (inconclusive).
                    # A generation learns only from changes recorded on it (``generations.fresh_learning``).
                    print("no early clean stop: every reached test runs unless a failure or the budget ends the check")
                    if manifest.get("generation") and not fresh_learning(manifest):
                        learn = []
                    method = method_class(eps_clean=-math.inf, exhaustive=True, cover_floor=floor)
                else:
                    # Opted in: a clean stop at the threshold set on the recorded changes for this miss rate. The method
                    # then learns from the half of them the threshold was not set on (``stopping.calibration_split``).
                    # Without a threshold (too few recorded regressions of the change's group, or a generation with no
                    # changes recorded on it) it runs every reached test, as by default.
                    tau, learn, basis = clean_threshold(history_dir, history, catalog, cs, miss_rate, learn, strategy)
                    print(basis)
                    method = method_class(eps_clean=tau, exhaustive=True, cover_floor=floor)
                ctx.train_variants = learn
                log = method.run(ctx, oracle)
                if floor:
                    enforce_floor_verdict(ctx, log)
            # The first failure has given the verdict. With keep_going the other reached tests run as well, so that the
            # verdict can list every test the change makes fail; ``extra`` counts the steps they add to the log.
            extra = _keep_going(ctx, log, oracle) if keep_going and log.stop_reason == "regression" else 0
        finally:
            sut.unload()  # also when a test with no outcome (``NoOutcome``) ends the check

    # the failures in the order they came, the first one the verdict's; then those found by keeping going
    first = [t for t, ok, _ in log.steps[: len(log.steps) - extra] if not ok]
    later = [t for t, ok, _ in log.steps[len(log.steps) - extra :] if not ok]
    failed = first + later
    # for a batch, each failing test's suspects: the members whose own replay reaches it or fails it (the day's map)
    suspected = {t: day["owners"].get(t, []) for t in failed} if day else {}
    # the diverged tests that could still tell something: they pass on the original app and were not run
    unrun = len([t for t in diverged if passes[t] and t not in log.executed])
    left = f" ({unrun} tests the change reaches were not run)" if unrun else ""
    if floor and log.stop_reason == "clean":
        left = f", after the coverage floor{left}"
    if found:
        verdict = f"REGRESSION: {', '.join(first)} failed in the replay, before any model call"
    elif not diverged:
        verdict = "no regression: no test sends the model anything new, and none that passes on the original app fails"
    elif log.stop_reason == "regression":
        verdict = f"REGRESSION: {', '.join(first)} failed"
    elif log.stop_reason == "exhausted":
        verdict = "no regression: every test the change reaches ran and passed"
    elif log.stop_reason == "clean":  # only with a miss rate: by default the threshold is minus infinity
        verdict = f"no regression: stopped at a miss rate of at most {miss_rate:.0%}{left}"
    else:
        verdict = f"no failure within the budget{left}"
    if keep_going and log.stop_reason == "regression":
        also = f"{', '.join(later)} failed too" if later else "none failed"
        verdict += f"; kept going: {extra} more tests run, {also}{left}"
    live = len(log.steps) - len(found)  # the failures the replay found were not run
    share = log.cost / history.total_cost()
    spent = (
        f"{live} tests run with the model, {log.cost:,.0f} tokens ({share:.0%} of the suite), {runner.seconds:.0f} s"
    )
    if not manifest.get("generation"):
        spent += f" (the whole suite takes about {history.total_seconds():.0f} s, one test at a time)"
    p = f"; P(something broke) = {log.p_broken:.2f}" if log.p_broken is not None else ""
    print(f"{verdict}\n{spent}{p}")
    # The components the posterior holds responsible (a probability of 0.2 or more, six at most): for a batch, which
    # of its changes the failure points at.
    blamed = [f"{c} {pc:.2f}" for c, pc in (getattr(log, "blame", None) or []) if pc >= 0.2]
    if blamed:
        print("blamed: " + ", ".join(blamed[:6]))
    # with no suspect, by the replay no member alone changes the test's outcome: the members make it fail only together
    for t, named in suspected.items():
        if named:
            print(f"suspects for {t} (the members whose own replay reaches it or fails it): {', '.join(named)}")
        else:
            print(f"no member reaches {t} on its own: the members make it fail only together")
    # the tests whose outcome on the changed copy is now known: those run, and those that replayed and pass on the
    # original app (one that fails there checks nothing)
    known = log.executed + sorted(t for t in replayed if passes[t] and t not in log.executed)
    _print_coverage(cs, known, history, catalog, original)
    if isolate and failed:
        # Diagnose the first failing test: the failure to reproduce is its classification and failed checks
        # (``failure_signature``). The diagnosis has its own budget, tokens and verdict, apart from the check's.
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


def _keep_going(ctx: SelectionContext, log: ExecutionLog, oracle) -> int:
    """``--keep-going``: after the first failure, which has given the verdict, run the reached tests not run yet, so
    that the check lists every test the change makes fail. The order no longer matters for the verdict, so they run
    cheapest first while the rest of the budget covers their expected cost. A test with no outcome ends the list:
    the verdict stands, and the failures listed are those found before it. Returns how many tests ran."""
    done = set(log.executed)
    rest = sorted((t for t in ctx.tests() if ctx.runnable(t) and t not in done), key=ctx.cost)
    print(f"keep going: the verdict stands; the {len(rest)} reached tests not run yet run now, cheapest first")
    remaining, ran = ctx.budget - log.cost, 0
    for t in rest:
        if ctx.cost(t) > remaining:  # cheapest first: no later test fits either
            break
        try:
            passed, cost = oracle(t)
        except NoOutcome as stop:
            print(f"keep going stopped: {stop.test_id} gave no outcome ({stop.reason}); the list ends here")
            break
        log.steps.append((t, passed, cost))
        remaining -= cost
        ran += 1
    return ran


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


def _print_coverage(cs, executed, history, catalog, original):
    """Print the change coverage of ``executed``, the tests whose outcome on the changed copy is known, what they
    invoked of the app, and what of the change they left out: the affected properties none of them checks, the
    affected workflows none of them ran, the affected features and the refusals in the changed code none of them
    reached. The app's components and its refusals are read off ``original``, the original app the recording ran
    on: its line numbers are those of the runs' line coverage."""
    props = load_properties()
    affected = affected_properties(cs, history, catalog, props)
    workflows = affected_workflows(cs, history, catalog)
    cov = change_coverage(cs, executed, history, catalog, props, original, affected, workflows)
    parts = []
    if cov["component_coverage"] is not None:
        parts.append(f"{cov['component_coverage']:.0%} of the changed components exercised")
    if cov["affected_property_coverage"] is not None:
        parts.append(f"{cov['affected_property_coverage']:.0%} of the {len(affected)} affected properties checked")
    if cov["affected_workflow_coverage"] is not None:
        parts.append(f"{cov['affected_workflow_coverage']:.0%} of the {len(workflows)} affected workflows run")
    feats, paths = affected_features(cs), affected_error_paths(cs, original)
    if cov["affected_feature_coverage"] is not None:
        parts.append(f"{cov['affected_feature_coverage']:.0%} of the {len(feats)} affected features reached")
    if cov["error_path_coverage"] is not None:
        parts.append(f"{cov['error_path_coverage']:.0%} of the {len(paths)} refusals in the changed code reached")
    if parts:
        print("coverage: " + ", ".join(parts))
    # what the tests invoked on the original app, out of what the app has (its configuration aside)
    deps = set().union(*(invoked(history, t) for t in executed)) if executed else set()
    counts = [
        f"{sum(f'{dim}:{n}' in deps for n in names)} of {len(names)} {dim}s"
        for dim, names in _components(original).items()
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
    # what the tests were sent or used on the original app: the refusals they reached are among it
    deps = set().union(*(history.deps(t) for t in executed)) if executed else set()
    missed = [str(p) for p in paths if not p.reached(deps)]
    if missed:
        print("refusals in the changed code not reached: " + "; ".join(missed))
