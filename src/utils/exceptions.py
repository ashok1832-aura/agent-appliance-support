"""Shared exceptions."""

from __future__ import annotations


class ConfigError(ValueError):
    """Raised when the agent config (the UI payload) is invalid."""
