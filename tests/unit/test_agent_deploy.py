from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from src import agent_deploy
from tests.conftest import use_config, write_yaml


class _Version(SimpleNamespace):
    """Foundry's version object is also a mapping of the raw response (``.get("error")``)."""

    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)


class _FakeAgents:
    def __init__(self, error: Exception | None = None, statuses: tuple[str, ...] = ("creating", "active")) -> None:
        self.error, self.calls = error, []
        self.statuses = list(statuses)

    def create_version(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(name=kwargs["agent_name"], version="3")

    def get_version(self, *, agent_name: str, agent_version: str) -> Any:
        status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        error = {"code": "ImageError", "message": "Container image not found."} if status == "failed" else None
        return _Version(name=agent_name, version=agent_version, status=status, error=error,
                        instance_identity=SimpleNamespace(principal_id="pid-1"))


@pytest.fixture
def fake_project(monkeypatch: pytest.MonkeyPatch) -> _FakeAgents:
    agents = _FakeAgents()
    monkeypatch.setattr(agent_deploy, "AIProjectClient", lambda **kwargs: SimpleNamespace(agents=agents, kwargs=kwargs))
    monkeypatch.setattr(agent_deploy, "DefaultAzureCredential", lambda: object())
    monkeypatch.setattr(agent_deploy, "POLL_INTERVAL_SECONDS", 0)
    monkeypatch.setenv("ACR_NAME", "myacr")
    monkeypatch.setenv("FOUNDRY_AGENT_IMAGE_TAG", "abc123")
    return agents


def test_deploy_registers_hosted_agent(loaded_config: Path, fake_project: _FakeAgents,
                                       monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIDDLER_TOKEN", "must-not-leak")
    monkeypatch.setenv("KEY_VAULT_NAME", "kv")

    result = agent_deploy.deploy()

    assert result == {"status": "deployed", "resource_name": "leave-policy-agent",
                      "endpoint": "https://acct.services.ai.azure.com/api/projects/proj", "foundry_version": "3"}
    call = fake_project.calls[0]
    definition = call["definition"]
    assert call["agent_name"] == "leave-policy-agent"
    assert definition.container_configuration.image == "myacr.azurecr.io/leave-policy-agent:abc123"
    assert definition.rai_config.rai_policy_name.endswith("/raiPolicies/strict")
    # Secrets are never placed in the container env — the agent reads them from Key Vault.
    assert definition.environment_variables == {"AZURE_CREDENTIAL_TYPE": "managed_identity", "KEY_VAULT_NAME": "kv"}
    assert (definition.cpu, definition.memory) == (agent_deploy.CONTAINER_CPU, agent_deploy.CONTAINER_MEMORY)
    assert call["metadata"] == {"domain": "hr", "year": "2026"}


def test_deploy_without_guardrail(tmp_path: Path, classic_payload: dict[str, Any], fake_project: _FakeAgents,
                                  monkeypatch: pytest.MonkeyPatch) -> None:
    classic_payload["agent"].pop("Guardrail")
    use_config(monkeypatch, write_yaml(tmp_path / "c.yaml", classic_payload))
    assert agent_deploy.deploy()["status"] == "deployed"
    assert fake_project.calls[0]["definition"].rai_config is None


def test_deploy_failure_is_returned_not_raised(loaded_config: Path, fake_project: _FakeAgents) -> None:
    fake_project.error = RuntimeError("ImageError")
    result = agent_deploy.deploy()
    assert result["status"] == "failed" and result["detail"] == "ImageError"


def test_deploy_requires_acr(loaded_config: Path, fake_project: _FakeAgents, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ACR_NAME")
    result = agent_deploy.deploy()
    assert result["status"] == "failed" and "ACR_NAME" in result["detail"]


def test_main_writes_result_and_exits_zero(loaded_config: Path, fake_project: _FakeAgents, tmp_path: Path,
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "deploy_result.json"
    fake_project.error = RuntimeError("boom")
    assert agent_deploy.main() == 0
    assert json.loads(out.read_text())["status"] == "failed"


def test_version_metadata_limits() -> None:
    fields = {f"k{i}": "v" * 600 for i in range(20)}
    meta = agent_deploy._version_metadata(fields)
    assert meta is not None and len(meta) == 16 and all(len(v) == 512 for v in meta.values())
    assert agent_deploy._version_metadata({}) is None


def test_deploy_fails_when_version_fails_to_provision(loaded_config: Path, fake_project: _FakeAgents) -> None:
    fake_project.statuses = ["creating", "failed"]
    result = agent_deploy.deploy()
    assert result["status"] == "failed"
    assert result["detail"].endswith("failed to provision: ImageError: Container image not found.")


def test_deploy_fails_when_version_never_becomes_active(
    loaded_config: Path, fake_project: _FakeAgents, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_project.statuses = ["creating"]
    monkeypatch.setattr(agent_deploy, "ACTIVE_TIMEOUT_SECONDS", 0)
    result = agent_deploy.deploy()
    assert result["status"] == "failed" and result["error"] == "TimeoutError"
