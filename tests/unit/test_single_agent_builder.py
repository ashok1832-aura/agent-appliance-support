from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from agent_framework import Agent, FunctionTool
from agent_framework.foundry import FoundryChatClient

from src.agent import single_agent_builder
from src.agent.single_agent_builder import SingleAgentBuilder
from tests.conftest import use_config, write_yaml


@pytest.mark.parametrize("fixture", ["classic_payload", "agentic_payload"])
def test_builds_agent_with_kb_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, fixture: str
) -> None:
    payload: dict[str, Any] = request.getfixturevalue(fixture)
    use_config(monkeypatch, write_yaml(tmp_path / "agent-config.yaml", payload))
    models: list[str] = []

    def client_for(model: str) -> Any:
        models.append(model)
        return FoundryChatClient(project_endpoint="https://acct.services.ai.azure.com/api/projects/p",
                                 model=model, credential=object())

    monkeypatch.setattr(single_agent_builder, "build_client", client_for)
    agent = SingleAgentBuilder().build_agent()

    assert isinstance(agent, Agent)
    assert agent.name == "leave-policy-agent"
    assert models == ["gpt-5.4-mini"]
    tools = agent.default_options["tools"]
    assert len(tools) == 1 and isinstance(tools[0], FunctionTool)
    assert tools[0].name == "query_leave_policy"
    assert agent.default_options.get("instructions") == "Always search the knowledge base first."
    assert agent.default_options.get("store") is None  # never forced off
