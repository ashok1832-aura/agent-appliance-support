"""Both RAG modes produce one @tool FunctionTool whose only parameter is ``query``."""

from __future__ import annotations

from typing import Any

import pytest
from agent_framework import FunctionTool

from src.agent.tools import agentic_rag_tool, classic_rag_tool
from src.agent.tools.tools_builder import ToolsBuilder
from src.utils.exceptions import ConfigError
from tests.conftest import AGENTIC_TOOL, CLASSIC_TOOL


@pytest.mark.parametrize("entry", [CLASSIC_TOOL, AGENTIC_TOOL], ids=["classic", "agentic"])
def test_builds_function_tool_from_payload(entry: dict[str, Any]) -> None:
    [kb_tool] = ToolsBuilder.build([entry])
    assert isinstance(kb_tool, FunctionTool)
    assert kb_tool.name == entry["name"]
    assert kb_tool.description == entry["description"]
    assert list(kb_tool.parameters()["properties"]) == ["query"]
    assert kb_tool.parameters()["required"] == ["query"]


def test_unknown_type_rejected() -> None:
    with pytest.raises(ConfigError, match="Unknown tool type"):
        ToolsBuilder.build([{**CLASSIC_TOOL, "type": "mcp"}])


@pytest.mark.parametrize("key", ["endpoint", "index_name", "search_type", "top_k"])
def test_classic_missing_field(key: str) -> None:
    entry = {**CLASSIC_TOOL, "config": {k: v for k, v in CLASSIC_TOOL["config"].items() if k != key}}
    with pytest.raises(ConfigError, match=key):
        classic_rag_tool.build_classic_rag_tool(entry)


@pytest.mark.parametrize("key", ["endpoint", "knowledge_base_name"])
def test_agentic_missing_field(key: str) -> None:
    entry = {**AGENTIC_TOOL, "config": {k: v for k, v in AGENTIC_TOOL["config"].items() if k != key}}
    with pytest.raises(ConfigError, match=key):
        agentic_rag_tool.build_agentic_rag_tool(entry)


def test_classic_tool_queries_index_with_payload_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    def fake_search(query: str, **kwargs: Any) -> list[dict[str, Any]]:
        calls.append({"query": query, **kwargs})
        return [{"chunk": "Casual leave: 12 days", "title": "leave-policy.pdf"}]

    monkeypatch.setattr(classic_rag_tool.azure_search_client, "search", fake_search)

    result = classic_rag_tool.build_classic_rag_tool(CLASSIC_TOOL)(query="casual leave")

    assert result == "[SOURCE: leave-policy.pdf]\nCasual leave: 12 days"
    assert calls == [{
        "query": "casual leave", "endpoint": "https://svc.search.windows.net", "index_name": "hr-leave-policy",
        "search_type": "semantic", "top_k": 5, "semantic_configuration_name": None,
    }]


def test_classic_tool_no_results(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(classic_rag_tool.azure_search_client, "search", lambda q, **kw: [])
    assert classic_rag_tool.build_classic_rag_tool(CLASSIC_TOOL)(query="x") == ""


def test_classic_rejects_unsupported_search_type() -> None:
    entry = {**CLASSIC_TOOL, "config": {**CLASSIC_TOOL["config"], "search_type": "keyword_hybrid"}}
    with pytest.raises(ConfigError, match="search_type"):
        classic_rag_tool.build_classic_rag_tool(entry)


def test_agentic_tool_retrieves_with_payload_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    def fake_retrieve(query: str, **kwargs: Any) -> str:
        calls.append({"query": query, **kwargs})
        return "grounding\n\n[SOURCE: a.pdf]"

    monkeypatch.setattr(agentic_rag_tool.knowledge_base_client, "retrieve", fake_retrieve)

    result = agentic_rag_tool.build_agentic_rag_tool(AGENTIC_TOOL)(query="compare casual and sick leave")

    assert result == "grounding\n\n[SOURCE: a.pdf]"
    assert calls == [{
        "query": "compare casual and sick leave", "endpoint": "https://svc.search.windows.net",
        "knowledge_base_name": "hr-leave-kb", "reasoning_effort": "low", "output_mode": "extractive_data",
    }]


def test_agentic_tool_defaults_and_no_results(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}
    monkeypatch.setattr(agentic_rag_tool.knowledge_base_client, "retrieve", lambda q, **kw: seen.update(kw) or "")
    entry = {**AGENTIC_TOOL, "config": {"endpoint": "https://svc", "knowledge_base_name": "kb"}}
    assert agentic_rag_tool.build_agentic_rag_tool(entry)(query="x") == ""
    assert seen["reasoning_effort"] == "low"
    assert seen["output_mode"] == "extractive_data"
