"""Export-time span fixes for Fiddler. See common/README.md § "Layer 1 — Observability".

Fiddler maps MAF's OpenTelemetry GenAI attributes natively (span type from
``gen_ai.operation.name``, input/output from ``gen_ai.input.messages`` / ``gen_ai.output.messages``,
tool I/O from ``gen_ai.tool.call.*``, session from ``gen_ai.conversation.id``). Ended spans are
immutable, so ``FiddlerSpanExporter`` wraps the OTLP exporter and fixes only what MAF on Foundry
gets wrong, through a read-only proxy:

  * a span whose parent is REMOTE is exported as a root — the Foundry agent server parents
    ``invoke_agent`` under the caller's ``traceparent`` (Foundry's gateway span), which never
    reaches Fiddler, so every turn showed as "(Orphan)". The trace id is kept;
  * ``gen_ai.conversation.id`` is re-applied with the trace's session id — MAF overwrites it on
    the follow-up ``chat`` span, splitting the turn into two sessions;
  * ``gen_ai.llm.context`` (Fiddler's ``retrieval_context``) is set on an LLM call from the tool
    results in its input — MAF has no such attribute, and the faithfulness rules need it;
  * ``gen_ai.llm.input.user`` is set to the turn's latest user message alone — ``gen_ai.input.messages``
    carries the whole conversation, so a safety check reading it scores a risky question low when it
    follows a long harmless chat. The safety rule reads this attribute instead;
  * each batch is ordered parents-first (a parent and child can share a start time).

``FlushOnTurnEnd`` ships a turn's spans as soon as its root span (``invoke_agent``) ends, on a
background thread — so a turn's spans travel together and are not left in the buffer if Foundry
suspends an idle session container.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from typing import Any

from opentelemetry.sdk.trace import SpanProcessor
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult

from common.observability.providers.fiddler.fiddler_session import CONVERSATION_ID_ATTRIBUTE
from common.shared.log_helper import get_logger

logger = get_logger(__name__)

RETRIEVAL_CONTEXT_ATTRIBUTE = "gen_ai.llm.context"
LATEST_USER_MESSAGE_ATTRIBUTE = "gen_ai.llm.input.user"
_INPUT_MESSAGES_ATTRIBUTE = "gen_ai.input.messages"


def _messages(raw_messages: Any) -> list[Any]:
    try:
        messages = json.loads(raw_messages) if isinstance(raw_messages, str) else raw_messages
    except (TypeError, ValueError):
        return []
    return messages if isinstance(messages, list) else []


def latest_user_text(raw_messages: Any) -> str | None:
    """The text of the latest user message — the question this turn is answering."""
    for message in reversed(_messages(raw_messages)):
        if isinstance(message, dict) and message.get("role") == "user":
            texts = [p.get("content") for p in message.get("parts") or []
                     if isinstance(p, dict) and p.get("type") == "text" and p.get("content")]
            return "\n".join(str(t) for t in texts) or None
    return None


def tool_results_text(raw_messages: Any) -> str | None:
    """The tool results an LLM call was given in the CURRENT turn — its retrieval context.

    ``gen_ai.input.messages`` carries the whole conversation; tool results from earlier turns
    (before the latest user message) are history, not context for this answer.
    """
    messages = _messages(raw_messages)
    last_user = max((i for i, m in enumerate(messages) if isinstance(m, dict) and m.get("role") == "user"), default=-1)
    results: list[str] = []
    for message in messages[last_user + 1:]:
        for part in (message.get("parts") or []) if isinstance(message, dict) else []:
            if isinstance(part, dict) and part.get("type") == "tool_call_response":
                response = part.get("response") or part.get("content")
                if response:
                    results.append(response if isinstance(response, str) else json.dumps(response, ensure_ascii=False))
    return "\n\n".join(results) if results else None


def parents_first(spans: Any) -> list[Any]:
    """Order a batch so every span follows its in-batch parent (start time alone can tie)."""
    by_time = sorted(spans, key=lambda s: getattr(s, "start_time", 0) or 0)
    by_id = {s.context.span_id: s for s in by_time}
    placed: set[int] = set()
    ordered: list[Any] = []

    def place(span: Any) -> None:
        if span.context.span_id in placed:
            return
        placed.add(span.context.span_id)
        parent = getattr(span, "parent", None)
        if parent is not None and parent.span_id in by_id:
            place(by_id[parent.span_id])
        ordered.append(span)

    for span in by_time:
        place(span)
    return ordered


class _FixedSpan:
    """Read-only view of an ended span with extra ``attributes`` and a replaced ``parent``."""

    def __init__(self, span: Any, extra: dict[str, Any], parent: Any) -> None:
        self._span = span
        self.attributes = {**(span.attributes or {}), **extra}
        self.parent = parent

    def __getattr__(self, item: str) -> Any:
        return getattr(self._span, item)


class FiddlerSpanExporter(SpanExporter):  # type: ignore[misc]
    """Wraps the OTLP exporter and applies the fixes above to every span it ships."""

    def __init__(self, inner: Any, session_for_trace: Callable[[int], str]) -> None:
        self._inner = inner
        self._session_for_trace = session_for_trace

    def _fix(self, span: Any) -> Any:
        raw_messages = (span.attributes or {}).get(_INPUT_MESSAGES_ATTRIBUTE)
        extra = {
            CONVERSATION_ID_ATTRIBUTE: self._session_for_trace(span.context.trace_id),
            RETRIEVAL_CONTEXT_ATTRIBUTE: tool_results_text(raw_messages),
            LATEST_USER_MESSAGE_ATTRIBUTE: latest_user_text(raw_messages),
        }
        parent = None if span.parent is not None and span.parent.is_remote else span.parent
        return _FixedSpan(span, {k: v for k, v in extra.items() if v}, parent)

    def export(self, spans: Any) -> Any:
        fixed = []
        for span in parents_first(spans):
            try:
                fixed.append(self._fix(span))
            except Exception as exc:  # noqa: BLE001 - never drop a span over a fix
                logger.debug("Fiddler span fix skipped: %s", exc)
                fixed.append(span)
        return self._inner.export(fixed) if fixed else SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        self._inner.shutdown()

    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        return bool(self._inner.force_flush(timeout_millis))


class FlushOnTurnEnd(SpanProcessor):  # type: ignore[misc]
    """Wraps the BatchSpanProcessor; force-flushes it (off-thread) when a turn's root span ends."""

    def __init__(self, batch_processor: Any) -> None:
        self._batch = batch_processor

    def on_start(self, span: Any, parent_context: Any = None) -> None:
        self._batch.on_start(span, parent_context=parent_context)

    def on_end(self, span: Any) -> None:
        self._batch.on_end(span)
        if span.parent is None or span.parent.is_remote:
            threading.Thread(target=self._batch.force_flush, name="fiddler-flush", daemon=True).start()

    def shutdown(self) -> None:
        self._batch.shutdown()

    def force_flush(self, timeout_millis: int = 30_000) -> bool:
        return bool(self._batch.force_flush(timeout_millis))
