"""Map batch members to the tests they reach and prioritize suspects for a batch failure.

Each member is replayed alone against the baseline cassette. day_map reports reached tests, replayed
failures and members settled without model calls. A suspect reaches the failing test or fails its replay.
This identifies possible standalone causes under replay's repeatability and determinism assumptions.
A passing member can still participate in an interaction; isolation.py checks reproducing subsets live."""

import math
from pathlib import Path


def suspects(member_rows: dict[str, dict], test: str) -> list[str]:
    """The members whose own replay reaches ``test`` (it diverges there) or fails it. ``member_rows`` maps each
    member to its replay's rows, test id -> row, as ``Replays.rows`` holds them."""
    return [
        member
        for member, rows in member_rows.items()
        if test in rows and (not rows[test]["replayed"] or not rows[test]["passed"])
    ]


def halving_runs(n: int) -> int:
    """Idealized binary-split depth; excludes confirmation, interactions and invalid subsets (not live cost)."""
    return 0 if n <= 1 else math.ceil(math.log2(n))


def day_map(member_rows: dict[str, dict], passes: dict[str, bool]) -> dict:
    """What the members' own replays say before any model call. ``member_rows`` maps each member to its replay's
    rows (test id -> row); ``passes`` says which tests pass on the original app. Returns:

    - ``reached``: member -> the tests its replay reaches (they diverge, so they need the model);
    - ``broken``: member -> the tests its replay fails that pass on the original app;
    - ``settled``: the members that reach no test and break none;
    - ``owners``: test -> the members that reach it or break it, for every test some member does. For a test that
      passes on the original app these are its suspects (``suspects``); one that fails there fails in every replay
      that runs it to the end, says nothing of any member, and is never run."""
    reached = {m: [t for t, r in rows.items() if not r["replayed"]] for m, rows in member_rows.items()}
    broken = {
        m: [t for t, r in rows.items() if r["replayed"] and not r["passed"] and passes.get(t)]
        for m, rows in member_rows.items()
    }
    owners = {}
    for m in member_rows:
        for t in reached[m] + broken[m]:
            owners.setdefault(t, []).append(m)
    settled = [m for m in member_rows if not reached[m] and not broken[m]]
    return {"reached": reached, "broken": broken, "settled": settled, "owners": owners}


def member_replays(members, cases, history_dir: Path, backend: str, home: Path) -> dict[str, dict[str, dict]]:
    """Each member applied alone to a copy of the app under ``home`` and replayed on ``cases`` against the
    recording's cassette: member -> test id -> its replay's row. The cassette answers alone: no model is called."""
    from traceeval.mutation import get_mutation, materialize_variant

    from .replay_first import cassette_replay
    from .sutloader import load_sut

    rows = {}
    for member in members:
        sut_dir, _ = materialize_variant(get_mutation(member), home)
        sut = load_sut(sut_dir)
        try:
            rows[member] = {r["test_id"]: r for r in cassette_replay(sut, cases, history_dir, backend, member)}
        finally:
            sut.unload()
    return rows
