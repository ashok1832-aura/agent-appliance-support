from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from src.config.config import get_config
from src.utils import metadata_client, metadata_create, metadata_update
from tests.conftest import use_config, write_yaml


def test_registration_body(loaded_config: Path) -> None:
    body = metadata_create.build_registration("agent-repo")
    assert body["repo_name"] == "agent-repo"
    assert body["display_name"] == "leave-policy-agent"
    assert (body["workspace_id"], body["project_id"]) == ("ws-1", "proj-1")
    assert body["scaffold_type"] == "singleagent"
    assert body["multiagent"] is False
    assert body["spec"] == {"agent": get_config().agent}
    assert body["metadata_fields"] == {"domain": "hr", "year": "2026"}


def test_create_main_writes_ids(loaded_config: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)  # hand-off files are written to the working directory
    ids = tmp_path / "metadata_ids.json"
    monkeypatch.setenv("METADATA_SERVICE_URL", "https://meta.example/")
    posted: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(metadata_client, "post",
                        lambda url, body: posted.append((url, body)) or {"agent_id": "a1", "version_id": "v1"})

    assert metadata_create.main() == 0
    assert posted[0][0] == "https://meta.example/agents"
    assert json.loads(ids.read_text()) == {"agent_id": "a1", "version_id": "v1"}


def test_create_main_without_workspace_or_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, classic_payload: dict[str, Any]
) -> None:
    del classic_payload["agent"]["project_id"]
    use_config(monkeypatch, write_yaml(tmp_path / "agent.yaml", classic_payload))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("METADATA_SERVICE_URL", "https://meta.example/")
    monkeypatch.setattr(metadata_client, "post", lambda url, body: pytest.fail("must not register"))
    assert metadata_create.main() == 0
    assert json.loads((tmp_path / "metadata_ids.json").read_text()) == {"agent_id": "", "version_id": ""}


def test_create_main_without_service(loaded_config: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    ids = tmp_path / "metadata_ids.json"
    assert metadata_create.main() == 0
    assert json.loads(ids.read_text()) == {"agent_id": "", "version_id": ""}


@pytest.mark.parametrize(("status", "exit_code"), [("deployed", 0), ("failed", 1)])
def test_update_main(
    loaded_config: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: str, exit_code: int
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "deploy_result.json").write_text(
        json.dumps({"status": status, "resource_name": "r", "endpoint": "e", "foundry_version": "12", "error": "E"})
    )
    (tmp_path / "metadata_ids.json").write_text(json.dumps({"agent_id": "a1", "version_id": "v1"}))
    monkeypatch.setenv("METADATA_SERVICE_URL", "https://meta.example")
    patched: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(metadata_client, "patch", lambda url, body: patched.append((url, body)) or True)

    assert metadata_update.main() == exit_code
    assert patched[0][0] == "https://meta.example/agents/a1/versions/v1"
    assert patched[0][1]["status"] == status
    if status == "deployed":
        assert patched[0][1]["foundry_version"] == "12"


def test_update_main_missing_result(loaded_config: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)  # no deploy_result.json here
    assert metadata_update.main() == 1


def test_client_retries_then_gives_up(loaded_config: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    attempts: list[int] = []

    def failing(*args: Any, **kwargs: Any) -> Any:
        attempts.append(1)
        raise ConnectionError("down")

    monkeypatch.setattr(metadata_client.requests, "request", failing)
    monkeypatch.setattr(metadata_client.time, "sleep", lambda s: None)
    assert metadata_client.post("https://meta.example/agents", {}) is None
    assert len(attempts) == 3
