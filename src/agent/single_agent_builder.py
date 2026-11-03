"""SingleAgentBuilder — builds the MAF Agent described by the agent config and attaches its KB tool."""

from __future__ import annotations

from agent_framework import Agent

from src.agent.client.client_builder import build_client
from src.agent.tools.tools_builder import ToolsBuilder
from src.config.config import get_config
from src.utils.log_helper import get_logger

logger = get_logger(__name__)


class SingleAgentBuilder:
    """Build the single agent from ``get_config().agent`` (required keys are checked when it loads)."""

    def build_agent(self) -> Agent:
        """Build and return the MAF ``Agent`` with its KB tool attached."""
        agent_config = get_config().agent
        agent = Agent(
            client=build_client(agent_config["model"]),
            name=agent_config["name"],
            description=agent_config.get("description", ""),
            instructions=agent_config["instruction"],
            tools=ToolsBuilder.build(agent_config["tools"]),
        )
        logger.info("✅ Built agent: %s", agent_config["name"])
        return agent
