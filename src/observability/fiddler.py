"""Thin hook into the shared Fiddler implementation in ``common/`` (copied in at scaffold time).

Best-effort: never raises, and a no-op unless the payload's ``Observability.Platform_Name`` is
``fiddler`` and the Fiddler URL / token are available. Once wired, every turn is traced to Fiddler
(and shipped when the turn ends); live scoring is server-side — Fiddler Evaluator Rules on those
spans, provisioned by the pipeline's monitor step.
"""

from __future__ import annotations

from types import SimpleNamespace

from common.observability.providers.fiddler.setup_observability import setup_fiddler_observability
from src.config.config import get_config
from src.utils.log_helper import get_logger

logger = get_logger(__name__)


def setup_tracing() -> bool:
    """Wire OpenTelemetry → Fiddler. Call once at startup, before the agent is built."""
    try:
        cfg = get_config()
        return bool(
            setup_fiddler_observability(
                config=SimpleNamespace(
                    observability_platform=(cfg.agent.get("Observability") or {}).get("Platform_Name"),
                    fiddler_url=cfg.fiddler_url,
                    fiddler_token=cfg.fiddler_token,
                    agent_name=cfg.agent["name"],
                    session_id=cfg.foundry_session_id,
                )
            )
        )
    except Exception as exc:
        logger.warning("⚠️ Fiddler tracing skipped: %s", exc)
        return False
