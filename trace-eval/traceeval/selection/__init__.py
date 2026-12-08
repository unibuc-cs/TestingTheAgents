"""Test-selection strategies: the baselines, the proposed adaptive method, the methods adapted from the literature,
and the registry that names them all. The shared rules are in base.py."""

from . import adapted, adaptive_bayes, extras, factorized  # noqa: F401  (registers the strategies)
from .base import SelectionContext, Strategy, affinity, matches
from .strategies import CORE, STRATEGIES, get_strategy

__all__ = ["CORE", "STRATEGIES", "SelectionContext", "Strategy", "affinity", "get_strategy", "matches"]
