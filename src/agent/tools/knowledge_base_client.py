"""Azure AI Search Knowledge Base retrieval (agentic RAG) via the official ``KnowledgeBaseRetrievalClient``.

The Knowledge Base can plan sub-queries (reasoning effort ``low``/``medium``), retrieve across its
knowledge sources and return grounding data (``extractive_data``) or a synthesized answer
(``answer_synthesis``). Request-level reasoning effort / output mode need the PREVIEW
``azure-search-documents`` build — the GA build supports ``minimal`` only.

Failures are logged and re-raised; MAF reports a failed tool call to the model.
"""

from __future__ import annotations

from typing import Any

from azure.core.exceptions import HttpResponseError
from azure.search.documents.knowledgebases import KnowledgeBaseRetrievalClient
from azure.search.documents.knowledgebases import models as kb

from src.agent.client import client_builder
from src.utils.log_helper import get_logger

logger = get_logger(__name__)

_EFFORTS: dict[str, Any] = {
    "minimal": kb.KnowledgeRetrievalMinimalReasoningEffort,
    "low": kb.KnowledgeRetrievalLowReasoningEffort,
    "medium": kb.KnowledgeRetrievalMediumReasoningEffort,
}


def build_request(query: str, reasoning_effort: str, output_mode: str) -> kb.KnowledgeBaseRetrievalRequest:
    kwargs: dict[str, Any] = {
        "retrieval_reasoning_effort": _EFFORTS[reasoning_effort](),
        "output_mode": (
            kb.KnowledgeRetrievalOutputMode.ANSWER_SYNTHESIS
            if output_mode == "answer_synthesis"
            else kb.KnowledgeRetrievalOutputMode.EXTRACTIVE_DATA
        ),
    }
    if reasoning_effort == "minimal":
        # Minimal effort does no query planning: the query is sent as a single semantic intent.
        kwargs["intents"] = [kb.KnowledgeRetrievalSemanticIntent(search=query)]
    else:
        # low/medium: the Knowledge Base plans its own sub-queries from the message.
        message = kb.KnowledgeBaseMessage(role="user", content=[kb.KnowledgeBaseMessageTextContent(text=query)])
        kwargs["messages"] = [message]
    return kb.KnowledgeBaseRetrievalRequest(**kwargs)


def retrieve(
    query: str,
    *,
    endpoint: str,
    knowledge_base_name: str,
    reasoning_effort: str,
    output_mode: str,
) -> str:
    """Run one retrieval and return its text followed by ``[SOURCE: ...]`` references."""
    client = KnowledgeBaseRetrievalClient(
        endpoint=endpoint, credential=client_builder.get_credential(), knowledge_base_name=knowledge_base_name
    )
    try:
        result = client.retrieve(retrieval_request=build_request(query, reasoning_effort, output_mode))
    except HttpResponseError as exc:
        if exc.status_code == 403:
            logger.error(
                "❌ Knowledge Base '%s' 403 — grant 'Search Index Data Reader' on the search service to the "
                "agent's identity (its object id is logged by agent_deploy).", knowledge_base_name,
            )
        else:
            logger.error(
                "❌ Knowledge Base '%s' failed (HTTP %s): %s", knowledge_base_name, exc.status_code, exc.message
            )
        raise

    texts = [
        getattr(item, "text", None) for message in (result.response or []) for item in (message.content or [])
    ]
    text = "\n\n".join(t for t in texts if t).strip()
    sources: list[str] = []
    for ref in result.references or []:
        name = getattr(ref, "title", None) or getattr(ref, "url", None) or getattr(ref, "doc_key", None) or ref.id
        if name and str(name) not in sources:
            sources.append(str(name))

    logger.info("✅ Knowledge Base '%s' → %d chars, %d source(s)", knowledge_base_name, len(text), len(sources))
    if text and sources:
        text += "\n\n" + "\n".join(f"[SOURCE: {s}]" for s in sources)
    return text
