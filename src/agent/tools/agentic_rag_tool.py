"""Agentic RAG — an Azure AI Search KNOWLEDGE BASE attached to the agent as one ``@tool``.

Payload tool entry (``type: azure_search_agentic``):

    {"name": "query_kb", "type": "azure_search_agentic", "description": "...",
     "config": {"endpoint": "https://<svc>.search.windows.net", "knowledge_base_name": "...",
                "reasoning_effort": "low",            # optional: minimal | low | medium
                "output_mode": "extractive_data"}}    # optional: extractive_data | answer_synthesis

The Knowledge Base plans and runs the retrieval server-side; the model only supplies ``query``.
"""

from __future__ import annotations

from typing import Annotated, Any

from agent_framework import tool

from src.agent.tools import knowledge_base_client
from src.utils.exceptions import ConfigError
from src.utils.log_helper import get_logger

logger = get_logger(__name__)

_REQUIRED = ("endpoint", "knowledge_base_name")


def build_agentic_rag_tool(entry: dict[str, Any]) -> Any:
    """Return a ``FunctionTool`` that retrieves from the configured Knowledge Base."""
    cfg: dict[str, Any] = entry.get("config") or {}
    missing = [k for k in ("name", "description") if not entry.get(k)] + [k for k in _REQUIRED if not cfg.get(k)]
    if missing:
        raise ConfigError(f"azure_search_agentic tool '{entry.get('name')}': missing required field(s) {missing}")

    endpoint: str = cfg["endpoint"]
    knowledge_base_name: str = cfg["knowledge_base_name"]
    reasoning_effort: str = cfg.get("reasoning_effort") or "low"
    output_mode: str = cfg.get("output_mode") or "extractive_data"

    @tool(name=entry["name"], description=entry["description"])
    def retrieve_from_knowledge_base(
        query: Annotated[str, "Natural-language question or search request for the knowledge base"],
    ) -> str:
        return knowledge_base_client.retrieve(
            query,
            endpoint=endpoint,
            knowledge_base_name=knowledge_base_name,
            reasoning_effort=reasoning_effort,
            output_mode=output_mode,
        )

    logger.info(
        "✅ Agentic RAG tool '%s' → knowledge base '%s' (effort=%s, output=%s)",
        entry["name"], knowledge_base_name, reasoning_effort, output_mode,
    )
    return retrieve_from_knowledge_base
