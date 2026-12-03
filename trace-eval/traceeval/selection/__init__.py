"""Test selection strategies: the baselines, the proposed adaptive method and the registry."""

from . import adapted, adaptive_bayes, extras, factorized  # noqa: F401  (registers the strategies)
from .base import SelectionContext, Strategy, affinity, matches
from .strategies import CORE, STRATEGIES, get_strategy

__all__ = ["CORE", "STRATEGIES", "SelectionContext", "Strategy", "affinity", "get_strategy", "matches"]
