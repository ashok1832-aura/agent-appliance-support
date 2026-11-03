"""One session id per trace + the agent identity on every span. See common/README.md § "Layer 1".

Fiddler groups a chat by ``gen_ai.conversation.id`` and wants ``gen_ai.agent.name`` /
``gen_ai.agent.id`` on every span; MAF sets them on some spans only.
"""

from __future__ import annotations

from collections import OrderedDict

from opentelemetry import baggage
from opentelemetry.context import Context
from opentelemetry.sdk.trace import Span, SpanProcessor
from opentelemetry.trace import get_current_span

from common.shared.log_helper import get_logger

logger = get_logger(__name__)

CONVERSATION_ID_ATTRIBUTE = "gen_ai.conversation.id"
AGENT_NAME_ATTRIBUTE = "gen_ai.agent.name"
AGENT_ID_ATTRIBUTE = "gen_ai.agent.id"

# W3C baggage the Foundry agent server propagates; the conversation spans a whole multi-turn chat.
_BAGGAGE_KEYS = ("azure.ai.agentserver.conversation_id", "azure.ai.agentserver.session_id")
_MAX_TRACKED_TRACES = 4096


class SessionProcessor(SpanProcessor):  # type: ignore[misc]
    """Session id per trace: Foundry baggage → the container's Foundry session → the trace id."""

    def __init__(self, *, default_session_id: str | None, agent_name: str) -> None:
        self._default_session_id = default_session_id
        self._agent_name = agent_name
        self._sessions: OrderedDict[int, str] = OrderedDict()

    def session_for_trace(self, trace_id: int) -> str:
        return self._sessions.get(trace_id) or format(trace_id, "032x")

    def on_start(self, span: Span, parent_context: Context | None = None) -> None:
        try:
            trace_id = span.context.trace_id
            if trace_id not in self._sessions:
                from_baggage = (baggage.get_baggage(key, context=parent_context) for key in _BAGGAGE_KEYS)
                self._sessions[trace_id] = str(next(filter(None, from_baggage), None)
                                               or self._default_session_id or format(trace_id, "032x"))
                if len(self._sessions) > _MAX_TRACKED_TRACES:
                    self._sessions.popitem(last=False)

            attributes = span.attributes or {}
            parent = getattr(get_current_span(parent_context), "attributes", None) or {}
            span.set_attribute(AGENT_NAME_ATTRIBUTE, attributes.get(AGENT_NAME_ATTRIBUTE)
                               or parent.get(AGENT_NAME_ATTRIBUTE) or self._agent_name)
            agent_id = attributes.get(AGENT_ID_ATTRIBUTE) or parent.get(AGENT_ID_ATTRIBUTE)
            if agent_id:
                span.set_attribute(AGENT_ID_ATTRIBUTE, agent_id)
        except Exception as exc:  # noqa: BLE001 - telemetry must never break the agent
            logger.debug("Fiddler session stamping skipped: %s", exc)
