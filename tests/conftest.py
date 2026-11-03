"""Shared fixtures: classic/agentic agent configs, config files, and isolation of process-wide state.

The fixtures have the shape of the RENDERED config (config/yaml-config/agent.yaml) — what the code reads.
"""

from __future__ import annotations

import copy
import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

# common/ (Fiddler) is copied into a scaffolded repo; inside the template repo it lives at
# azure/common, two levels up — make it importable so the suite runs in both places.
if importlib.util.find_spec("common") is None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from src.agent.client import client_builder  # noqa: E402
from src.config import config as config_module  # noqa: E402
from src.config.config import get_config  # noqa: E402

_BASE: dict[str, Any] = {
    "agent": {
        "foundry_project_endpoint": "https://acct.services.ai.azure.com/api/projects/proj",
        "name": "leave-policy-agent",
        "description": "Answers leave policy questions",
        "model": "gpt-5.4-mini",
        "instruction": "Always search the knowledge base first.",
        "tools": [],
        "Observability": {
            "Platform_Name": "fiddler",
            "Evaluation": "https://sa.blob.core.windows.net/c/gt.csv",
            "Evaluator_Model": "fiddler/llama3.1-8b",
            "Evaluator_Credential": "Fiddler Credential",
        },
        "Guardrail": {
            "rai_policy_resource_id": (
                "/subscriptions/0000/resourceGroups/rg/providers/Microsoft.CognitiveServices"
                "/accounts/acct/raiPolicies/strict"
            )
        },
        "metadata_fields": {"domain": "hr", "year": "2026"},
        "workspace_id": "ws-1",
        "project_id": "proj-1",
    },
}

CLASSIC_TOOL: dict[str, Any] = {
    "name": "query_leave_policy",
    "type": "azure_search",
    "description": "Search the leave policy documents",
    "config": {
        "endpoint": "https://svc.search.windows.net",
        "index_name": "hr-leave-policy",
        "search_type": "semantic",
        "top_k": 5,
    },
}

AGENTIC_TOOL: dict[str, Any] = {
    "name": "query_leave_policy",
    "type": "azure_search_agentic",
    "description": "Search the leave policy documents",
    "config": {
        "endpoint": "https://svc.search.windows.net",
        "knowledge_base_name": "hr-leave-kb",
        "reasoning_effort": "low",
        "output_mode": "extractive_data",
    },
}


def make_payload(tool: dict[str, Any]) -> dict[str, Any]:
    payload = copy.deepcopy(_BASE)
    payload["agent"]["tools"] = [copy.deepcopy(tool)]
    return payload


@pytest.fixture
def classic_payload() -> dict[str, Any]:
    return make_payload(CLASSIC_TOOL)


@pytest.fixture
def agentic_payload() -> dict[str, Any]:
    return make_payload(AGENTIC_TOOL)


def write_yaml(path: Path, data: dict[str, Any]) -> Path:
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def use_config(monkeypatch: pytest.MonkeyPatch, path: Path) -> Path:
    """Point get_config() at *path* (and drop any cached Config)."""
    monkeypatch.setenv("AGENT_CONFIG_PATH", str(path))
    get_config.cache_clear()
    return path


@pytest.fixture
def loaded_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, classic_payload: dict[str, Any]) -> Path:
    """Write the classic agent config and point get_config() at it."""
    return use_config(monkeypatch, write_yaml(tmp_path / "agent-config.yaml", classic_payload))


class FakeToken:
    # header.payload.signature with payload {"oid": "agent-oid", "appid": "app-1"}
    token = "x.eyJvaWQiOiAiYWdlbnQtb2lkIiwgImFwcGlkIjogImFwcC0xIn0.y"


class FakeCredential:
    def get_token(self, *scopes: str, **kwargs: Any) -> FakeToken:
        return FakeToken()


@pytest.fixture(autouse=True)
def _isolate(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Reset process-wide caches and keep Key Vault / real credentials out of every test."""
    get_config.cache_clear()
    client_builder.reset_credential()
    for var in ("AGENT_CONFIG_PATH", "FIDDLER_URL", "FIDDLER_TOKEN", "KEY_VAULT_NAME", "ACR_NAME",
                "FOUNDRY_AGENT_IMAGE_TAG", "METADATA_SERVICE_URL",
                "AZURE_CREDENTIAL_TYPE", "REPO_NAME",
                "DEPLOY_RESULT_PATH", "METADATA_IDS_PATH"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(client_builder, "get_credential", lambda: FakeCredential())
    monkeypatch.setattr(config_module.KeyVaultConfigReader, "load", lambda self, names: {})
    yield
    get_config.cache_clear()
    client_builder.reset_credential()
