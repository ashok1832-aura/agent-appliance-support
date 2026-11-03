"""Azure AI Search index query (classic RAG) via the official ``SearchClient``.

Failures are logged and re-raised; MAF reports a failed tool call to the model.
"""

from __future__ import annotations

from typing import Any

from azure.core.exceptions import HttpResponseError
from azure.search.documents import SearchClient

from src.agent.client import client_builder
from src.utils.log_helper import get_logger

logger = get_logger(__name__)

# Common text / source field names in Azure AI Search indexes (portal wizard and typical custom indexes).
_CONTENT_FIELDS = ("chunk", "content", "text", "page_content")
_SOURCE_FIELDS = ("title", "source", "file_name", "filepath", "chunk_id", "id")


def search(
    query: str,
    *,
    endpoint: str,
    index_name: str,
    search_type: str,
    top_k: int,
    semantic_configuration_name: str | None = None,
) -> list[dict[str, Any]]:
    """Query *index_name*. ``search_type`` is ``simple`` (keyword) or ``semantic`` (keyword + semantic
    re-rank; uses the index's default semantic configuration when none is named)."""
    client = SearchClient(endpoint=endpoint, index_name=index_name, credential=client_builder.get_credential())
    kwargs: dict[str, Any] = {"search_text": query, "top": top_k}
    if search_type == "semantic":
        kwargs["query_type"] = "semantic"
        if semantic_configuration_name:
            kwargs["semantic_configuration_name"] = semantic_configuration_name

    try:
        docs = [dict(doc) for doc in client.search(**kwargs)]
    except HttpResponseError as exc:
        if exc.status_code == 403:
            logger.error(
                "❌ Azure AI Search '%s' 403 — grant 'Search Index Data Reader' on the search service to the "
                "agent's identity (its object id is logged by agent_deploy).", index_name,
            )
        else:
            logger.error("❌ Azure AI Search '%s' failed (HTTP %s): %s", index_name, exc.status_code, exc.message)
        raise

    logger.info("✅ Azure AI Search '%s' → %d result(s) for %r", index_name, len(docs), query[:80])
    return docs


def format_results(docs: list[dict[str, Any]]) -> str:
    """Render documents as ``[SOURCE: <name>]`` blocks for the model."""
    blocks = []
    for doc in docs:
        text = _first_text(doc, _CONTENT_FIELDS)
        if text:
            blocks.append(f"[SOURCE: {_first_text(doc, _SOURCE_FIELDS) or 'unknown'}]\n{text}")
    return "\n\n".join(blocks)


def _first_text(doc: dict[str, Any], fields: tuple[str, ...]) -> str:
    for field in fields:
        value = doc.get(field)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""
