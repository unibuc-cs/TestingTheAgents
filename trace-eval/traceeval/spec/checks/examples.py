"""Run one catalog or inline scenario specified by an example clause.

Context and fixture patches override the case's inputs; expect replaces its checks.
An expect override allows tool refusals unless tool_errors says otherwise; crashes always fail.
The clause can also select an injected fault profile. See spec/catalog.yaml for examples."""

import time
from dataclasses import replace

from ..context import resolve
from ..model import ClauseResult
from .contracts import _make_case


def check(clause, ctx) -> ClauseResult:
    t0 = time.perf_counter()
    sc = resolve(clause.data, ctx.env())
    case = _make_case(sc, ctx)
    if sc.get("expect"):
        case = replace(case, expect={"tool_errors": "*", **sc["expect"]})
    rec = ctx.run(case, fault_profile=sc.get("fault_profile"), cache=False)
    failed = rec["failed_checks"]
    details = [f"case {case.id}: {case.request!r} -> {rec['final_message'][:120]!r}"]
    if failed:
        details += [f"failed check {c['name']}: {c.get('detail', '')}" for c in rec["checks"] if not c["ok"]]
    summary = "expected outcome observed" if rec["passed"] else f"failed checks: {', '.join(failed)}"
    cost = {"runs": 1, "seconds": round(time.perf_counter() - t0, 2)}
    return ClauseResult(clause.id, "example", "L1", "pass" if rec["passed"] else "fail", summary, details, cost)
