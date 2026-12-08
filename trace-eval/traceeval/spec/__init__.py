"""Experimental specification checks for the ContentOps application.

OpenSpec files under openspec/specs combine a change request with setting, contract, trace, example and placement
clauses. The runner applies their checkers to a changed app and builds evidence plus a code-reading brief.
This is a separate prototype; its limits and pending correctness work are recorded in TODO.md."""

from .model import SPECS_ROOT, Clause, Spec, load_spec, load_specs

__all__ = ["SPECS_ROOT", "Clause", "Spec", "load_spec", "load_specs"]
