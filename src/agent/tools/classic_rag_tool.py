"""Classic RAG — an Azure AI Search INDEX attached to the agent as one ``@tool``.

Payload tool entry (``type: azure_search``):

    {"name": "query_leave_policy", "type": "azure_search", "description": "...",
     "config": {"endpoint": "https://<svc>.search.windows.net", "index_name": "...",
                "search_type": "semantic", "top_k": 5,
                "semantic_configuration_name": "..."}}      # optional

Endpoint and index settings are captured in the closure; the model only supplies ``query``.
"""

from __future__ import annotations

from typing import Annotated, Any

from agent_framework import tool

from src.agent.tools import azure_search_client
from src.utils.exceptions import ConfigError
from src.utils.log_helper import get_logger

logger = get_logger(__name__)

_REQUIRED = ("endpoint", "index_name", "search_type", "top_k")
_SEARCH_TYPES = ("simple", "semantic")


def build_classic_rag_tool(entry: dict[str, Any]) -> Any:
    """Return a ``FunctionTool`` that queries the configured Azure AI Search index."""
    cfg: dict[str, Any] = entry.get("config") or {}
    missing = [k for k in ("name", "description") if not entry.get(k)] + [k for k in _REQUIRED if not cfg.get(k)]
    if missing:
        raise ConfigError(f"azure_search tool '{entry.get('name')}': missing required field(s) {missing}")
    if cfg["search_type"] not in _SEARCH_TYPES:
        raise ConfigError(f"azure_search tool '{entry['name']}': search_type must be one of {list(_SEARCH_TYPES)}")

    endpoint: str = cfg["endpoint"]
    index_name: str = cfg["index_name"]
    search_type: str = cfg["search_type"]
    top_k = int(cfg["top_k"])
    semantic_configuration_name: str | None = cfg.get("semantic_configuration_name")

    @tool(name=entry["name"], description=entry["description"])
    def search_knowledge_base(
        query: Annotated[str, "Natural-language search query for the knowledge base"],
    ) -> str:
        return azure_search_client.format_results(azure_search_client.search(
            query,
            endpoint=endpoint,
            index_name=index_name,
            search_type=search_type,
            top_k=top_k,
            semantic_configuration_name=semantic_configuration_name,
        ))

    logger.info("✅ Classic RAG tool '%s' → index '%s' (%s, top_k=%d)", entry["name"], index_name, search_type, top_k)
    return search_knowledge_base
