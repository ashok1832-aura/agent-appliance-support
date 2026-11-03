from __future__ import annotations

from typing import Any

import pytest
from azure.core.exceptions import HttpResponseError

from src.agent.tools import azure_search_client as client


class _FakeSearchClient:
    def __init__(self, docs: list[dict[str, Any]] | None = None, error: Exception | None = None) -> None:
        self.docs, self.error = docs or [], error
        self.init: dict[str, Any] = {}
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kwargs: Any) -> _FakeSearchClient:
        self.init = kwargs
        return self

    def search(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.docs


def _patch(monkeypatch: pytest.MonkeyPatch, fake: _FakeSearchClient) -> _FakeSearchClient:
    monkeypatch.setattr(client, "SearchClient", fake)
    return fake


def test_simple_query(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _patch(monkeypatch, _FakeSearchClient([{"chunk": "a"}]))
    docs = client.search("valves", endpoint="https://svc", index_name="idx", search_type="simple", top_k=3)
    assert docs == [{"chunk": "a"}]
    assert fake.init["endpoint"] == "https://svc" and fake.init["index_name"] == "idx"
    assert fake.calls == [{"search_text": "valves", "top": 3}]


def test_semantic_query(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _patch(monkeypatch, _FakeSearchClient())
    client.search("q", endpoint="https://svc", index_name="idx", search_type="semantic", top_k=5,
                  semantic_configuration_name="my-semantic")
    assert fake.calls[0]["query_type"] == "semantic"
    assert fake.calls[0]["semantic_configuration_name"] == "my-semantic"


def test_semantic_query_uses_index_default(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _patch(monkeypatch, _FakeSearchClient())
    client.search("q", endpoint="https://svc", index_name="idx", search_type="semantic", top_k=5)
    assert "semantic_configuration_name" not in fake.calls[0]


def test_http_error_is_raised(monkeypatch: pytest.MonkeyPatch) -> None:
    error = HttpResponseError(message="Forbidden")
    error.status_code = 403
    _patch(monkeypatch, _FakeSearchClient(error=error))
    with pytest.raises(HttpResponseError):
        client.search("q", endpoint="https://svc", index_name="idx", search_type="simple", top_k=1)


def test_format_results() -> None:
    docs = [
        {"chunk": "Casual leave: 12 days", "title": "leave-policy.pdf"},
        {"content": "Sick leave rules", "chunk_id": "c-2"},
        {"title": "empty.pdf"},
    ]
    expected = "[SOURCE: leave-policy.pdf]\nCasual leave: 12 days\n\n[SOURCE: c-2]\nSick leave rules"
    assert client.format_results(docs) == expected
