"""End-to-end through the real MAF Agent: the model calls the KB tool and answers from it.

A scripted chat client stands in for Foundry: on the first call it asks for the KB tool, on the
second (after the tool result is in the conversation) it answers. Everything else — tool
invocation, streaming — is real MAF.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest
from agent_framework import (
    BaseChatClient,
    ChatResponse,
    ChatResponseUpdate,
    Content,
    FunctionInvocationLayer,
    Message,
    ResponseStream,
)

from src.agent import single_agent_builder
from src.agent.single_agent_builder import SingleAgentBuilder
from src.agent.tools import classic_rag_tool
from tests.conftest import use_config, write_yaml

ANSWER = "Employees get 12 casual leave days a year [SOURCE: leave-policy.pdf]"


class ScriptedClient(FunctionInvocationLayer, BaseChatClient):  # type: ignore[misc]
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[list[Message]] = []

    def _reply(self, messages: Sequence[Message]) -> list[Content]:
        self.calls.append(list(messages))
        tool_done = any(c.type == "function_result" for m in messages for c in (m.contents or []))
        if tool_done:
            return [Content.from_text(ANSWER)]
        return [Content.from_function_call(call_id="c1", name="query_leave_policy",
                                           arguments={"query": "casual leave days"})]

    def _inner_get_response(self, *, messages: Sequence[Message], stream: bool,
                            options: Mapping[str, Any], **kwargs: Any) -> Any:
        contents = self._reply(messages)
        if not stream:
            async def _response() -> ChatResponse:
                return ChatResponse(messages=[Message(role="assistant", contents=contents)])
            return _response()

        async def _updates() -> Any:
            yield ChatResponseUpdate(role="assistant", contents=contents)
        return ResponseStream(_updates(), finalizer=ChatResponse.from_updates)


@pytest.fixture
def harness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, classic_payload: dict[str, Any]) -> dict[str, Any]:
    client = ScriptedClient()
    monkeypatch.setattr(single_agent_builder, "build_client", lambda model: client)
    queries: list[str] = []

    def fake_search(query: str, **kwargs: Any) -> list[dict[str, Any]]:
        queries.append(query)
        return [{"chunk": "Casual leave: 12 days per year", "title": "leave-policy.pdf"}]

    monkeypatch.setattr(classic_rag_tool.azure_search_client, "search", fake_search)


    use_config(monkeypatch, write_yaml(tmp_path / "agent-config.yaml", classic_payload))
    agent = SingleAgentBuilder().build_agent()
    return {"agent": agent, "client": client, "queries": queries}


async def test_non_streaming_turn_calls_kb_tool(harness: dict[str, Any]) -> None:
    response = await harness["agent"].run("How many casual leave days do I get?")

    assert response.text == ANSWER
    assert harness["queries"] == ["casual leave days"]
    assert len(harness["client"].calls) == 2  # tool call, then answer


async def test_streaming_turn_calls_kb_tool(harness: dict[str, Any]) -> None:
    text = ""
    async for update in harness["agent"].run("How many casual leave days do I get?", stream=True):
        text += update.text or ""

    assert ANSWER in text
    assert harness["queries"] == ["casual leave days"]

