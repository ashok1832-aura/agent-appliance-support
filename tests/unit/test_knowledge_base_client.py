from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from azure.core.exceptions import HttpResponseError
from azure.search.documents.knowledgebases import models as kb

from src.agent.tools import knowledge_base_client as kbc


def test_low_effort_sends_messages_for_query_planning() -> None:
    request = kbc.build_request("casual leave entitlement?", "low", "extractive_data")
    assert isinstance(request.retrieval_reasoning_effort, kb.KnowledgeRetrievalLowReasoningEffort)
    assert request.output_mode == kb.KnowledgeRetrievalOutputMode.EXTRACTIVE_DATA
    assert request.intents is None
    assert request.messages[0].content[0].text == "casual leave entitlement?"


def test_minimal_effort_sends_semantic_intent() -> None:
    request = kbc.build_request("q", "minimal", "answer_synthesis")
    assert isinstance(request.retrieval_reasoning_effort, kb.KnowledgeRetrievalMinimalReasoningEffort)
    assert request.output_mode == kb.KnowledgeRetrievalOutputMode.ANSWER_SYNTHESIS
    assert request.messages is None
    assert request.intents[0].search == "q"


class _FakeClient:
    def __init__(self, result: Any = None, error: Exception | None = None) -> None:
        self.result, self.error = result, error

    def __call__(self, **kwargs: Any) -> _FakeClient:
        return self

    def retrieve(self, *, retrieval_request: Any) -> Any:
        if self.error:
            raise self.error
        return self.result


def _result(texts: list[str], refs: list[Any]) -> Any:
    content = [SimpleNamespace(text=t) for t in texts]
    return SimpleNamespace(response=[SimpleNamespace(content=content)], references=refs)


def _retrieve() -> str:
    return kbc.retrieve("q", endpoint="https://svc", knowledge_base_name="kb",
                        reasoning_effort="low", output_mode="extractive_data")


def test_retrieve_returns_text_and_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    refs = [
        SimpleNamespace(title="leave-policy.pdf", id="0"),
        SimpleNamespace(title=None, url=None, doc_key="k1", id="1"),
        SimpleNamespace(title="leave-policy.pdf", id="2"),
    ]
    monkeypatch.setattr(kbc, "KnowledgeBaseRetrievalClient", _FakeClient(_result(["grounding"], refs)))
    assert _retrieve() == "grounding\n\n[SOURCE: leave-policy.pdf]\n[SOURCE: k1]"


def test_retrieve_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(kbc, "KnowledgeBaseRetrievalClient", _FakeClient(_result([], [])))
    assert _retrieve() == ""


def test_retrieve_error_is_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    error = HttpResponseError(message="Forbidden")
    error.status_code = 403
    monkeypatch.setattr(kbc, "KnowledgeBaseRetrievalClient", _FakeClient(error=error))
    with pytest.raises(HttpResponseError):
        _retrieve()
