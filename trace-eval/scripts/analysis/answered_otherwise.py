"""Summarize fresh answers that differ from a recording's cassette, using its unchanged control.

Report differences that occur in every repetition separately from those that vary between repetitions.
These patterns can suggest a serving change or batching effect; they do not identify the cause by themselves.

    python scripts/analysis/answered_otherwise.py <recording> [recording ...]"""

import sys

from replaylib import load

if len(sys.argv) < 2:
    raise SystemExit("usage: answered_otherwise.py <recording> [<recording> ...]")

rows = []
for workdir in sys.argv[1:]:
    h, _ = load(workdir)
    if not h.unchanged:
        raise SystemExit(f"{workdir} has no empty change: traceeval mutants --workdir {workdir} --only unchanged")
    runs = [r for stats in h.unchanged.values() for r in stats.runs]
    known = sum(r["cassette"]["known"] for r in runs)
    differ = sum(r["cassette"]["differ"] for r in runs)
    # the runs that end otherwise than the test's majority on the original app
    off = sum(r["passed"] != (h.baseline_pass_rate(r["test_id"]) >= 0.5) for r in runs)
    # per test: is a request answered otherwise in every run, in some, and are its runs one and the same (the
    # same count of other answers, the same tokens, the same final state)
    every = some = one_run = 0
    for stats in h.unchanged.values():
        hit = sum(r["cassette"]["differ"] > 0 for r in stats.runs)
        every += hit == len(stats.runs)
        some += 0 < hit < len(stats.runs)
        one_run += len({(r["cassette"]["differ"], r["tokens"], r["state_digest"]) for r in stats.runs}) == 1
    rows.append(
        f"| `{workdir}` | {differ:,} of {known:,} ({differ / known:.1%}) | {one_run} of {len(h.unchanged)} | "
        f"{every} | {some} | {off} of {len(runs)} | {len(h.unchanged_flips())} |"
    )

print()
print(
    "| recording | requests answered otherwise | tests whose runs are one and the same | tests with another answer "
    "in every run | in some runs | runs that end otherwise than the baseline | tests that flip |"
)
print("|---|---|---|---|---|---|---|")
print("\n".join(rows))
