"""Check test expectations, optionally judge answers with a model, and classify outcomes."""

from .scorers import Verdict, score_case

__all__ = ["Verdict", "score_case"]
