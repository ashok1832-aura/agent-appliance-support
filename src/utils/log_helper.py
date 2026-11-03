"""UTC logging helper — one root configuration shared by every module."""

from __future__ import annotations

import logging
import os
import time

_FORMAT = "%(asctime)s UTC | %(levelname)-8s | %(name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%dT%H:%M:%S"


class _UTCFormatter(logging.Formatter):
    """Render every timestamp in UTC."""

    converter = time.gmtime


def _configure_root() -> None:
    """Attach one UTC stream handler to the root logger (idempotent)."""
    root = logging.getLogger()
    if not any(getattr(h, "_aura_utc", False) for h in root.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(_UTCFormatter(_FORMAT, datefmt=_DATE_FORMAT))
        handler._aura_utc = True  # type: ignore[attr-defined]
        root.addHandler(handler)
    # LOG_LEVEL is read here directly: config.py imports this module, so this module
    # cannot depend on config.py.
    root.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())
    # The Azure SDKs log every HTTP request/response at INFO — keep them to warnings and errors.
    logging.getLogger("azure").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """Return a named logger backed by the UTC root configuration."""
    _configure_root()
    return logging.getLogger(name)
