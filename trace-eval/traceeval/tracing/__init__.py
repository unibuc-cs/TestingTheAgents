"""Collect execution events and source coverage, and export traces as OpenTelemetry spans."""

from .recorder import TraceRecorder

__all__ = ["TraceRecorder"]
