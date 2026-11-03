"""Fiddler tracing for Microsoft Agent Framework agents (Layer 1 — live traces).
See common/README.md § "Layer 1 — Observability".

    setup_fiddler_observability(config=...)   # once at startup; best-effort, never raises
"""

from __future__ import annotations

import logging
import re
from typing import Any

import fiddler_evals as fev
from agent_framework.observability import enable_sensitive_telemetry
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http import Compression
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from common.observability.providers.fiddler.fiddler_session import SessionProcessor
from common.observability.providers.fiddler.span_export import FiddlerSpanExporter, FlushOnTurnEnd
from common.shared.log_helper import get_logger

logger = get_logger(__name__)

# fiddler-evals' HTTP logger can emit the outbound Authorization header at INFO.
logging.getLogger("fiddler_evals.libs.http_client").setLevel(logging.WARNING)


def fiddler_name(name: str) -> str:
    """Fiddler names: letters, digits and underscores, starting with a letter."""
    name = re.sub(r"[^A-Za-z0-9_]", "_", name)
    return name if name[:1].isalpha() else f"app_{name}"


def provision_fiddler_entities(*, fiddler_url: str, fiddler_token: str, agent_name: str) -> str:
    """Get or create the agent's Fiddler Project + Application; returns the application id."""
    fev.init(url=fiddler_url, token=fiddler_token)
    project = fev.Project.get_or_create(name=fiddler_name(f"{agent_name}-project"))
    application = fev.Application.get_or_create(name=fiddler_name(f"{agent_name}-application"), project_id=project.id)
    return str(application.id)


def setup_fiddler_observability(*, config: Any) -> bool:
    """Send the agent's OpenTelemetry spans to Fiddler. Returns True when enabled.

    ``config`` exposes observability_platform, fiddler_url, fiddler_token, agent_name, session_id.
    """
    if (config.observability_platform or "").strip().lower() != "fiddler":
        logger.info("🔭 Fiddler observability disabled (Platform_Name=%s).", config.observability_platform)
        return False
    if not config.fiddler_url or not config.fiddler_token:
        logger.warning("⚠️ Platform_Name=fiddler but FIDDLER_URL/FIDDLER_TOKEN are missing — tracing disabled.")
        return False
    try:
        _configure(config)
        return True
    except Exception as exc:
        # Never log the traceback — some SDK errors carry the Authorization header.
        logger.error("❌ Fiddler observability setup failed; continuing without it. %s",
                     str(exc).replace(config.fiddler_token, "***")[:400])
        return False


def _configure(config: Any) -> None:
    app_id = provision_fiddler_entities(
        fiddler_url=config.fiddler_url, fiddler_token=config.fiddler_token, agent_name=config.agent_name,
    )
    # MAF binds to the global provider, which OpenTelemetry won't let us replace: attach to an
    # installed SDK provider, else install ours before the Foundry host is built.
    provider = trace.get_tracer_provider()
    if not isinstance(provider, TracerProvider):
        provider = TracerProvider(resource=Resource.create(
            {"application.id": app_id, "service.name": fiddler_name(config.agent_name)},
        ))
        trace.set_tracer_provider(provider)

    sessions = SessionProcessor(default_session_id=config.session_id, agent_name=config.agent_name)
    exporter = OTLPSpanExporter(
        endpoint=f"{config.fiddler_url.rstrip('/')}/v1/traces",
        headers={"authorization": f"Bearer {config.fiddler_token}", "fiddler-application-id": app_id},
        compression=Compression.Gzip,
    )
    provider.add_span_processor(sessions)
    # Each turn ships as one batch when its root span ends; the 60 s timer is only the fallback
    # (the 5 s default fires mid-turn and splits a turn across batches).
    provider.add_span_processor(FlushOnTurnEnd(BatchSpanProcessor(
        FiddlerSpanExporter(exporter, session_for_trace=sessions.session_for_trace), schedule_delay_millis=60_000,
    )))
    enable_sensitive_telemetry()  # MAF spans with prompt/response content
    logger.info("✅ Fiddler observability enabled (application_id=%s)", app_id)
