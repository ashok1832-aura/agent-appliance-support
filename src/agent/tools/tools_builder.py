"""ToolsBuilder — builds the agent's tools from the config's ``tools`` list.

    azure_search          → classic RAG  (Azure AI Search index)
    azure_search_agentic  → agentic RAG  (Azure AI Search Knowledge Base)
"""

from __future__ import annotations

from typing import Any

from src.agent.tools.agentic_rag_tool import build_agentic_rag_tool
from src.agent.tools.classic_rag_tool import build_classic_rag_tool
from src.utils.exceptions import ConfigError
from src.utils.log_helper import get_logger

logger = get_logger(__name__)

_BUILDERS = {
    "azure_search": build_classic_rag_tool,
    "azure_search_agentic": build_agentic_rag_tool,
}


class ToolsBuilder:
    @classmethod
    def build(cls, tools_config: list[dict[str, Any]]) -> list[Any]:
        """Build one ``@tool`` FunctionTool per entry."""
        tools = []
        for entry in tools_config:
            tool_type = entry.get("type", "")
            builder = _BUILDERS.get(tool_type)
            if builder is None:
                raise ConfigError(
                    f"Unknown tool type {tool_type!r} for tool '{entry.get('name')}'. "
                    f"Supported: {sorted(_BUILDERS)}."
                )
            tools.append(builder(entry))
        logger.info("✅ Built %d tool(s)", len(tools))
        return tools
