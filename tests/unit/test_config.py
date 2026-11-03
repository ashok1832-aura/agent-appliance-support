from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from src.config import config as config_module
from src.config.config import get_config
from src.config.config_reader import KeyVaultConfigReader, load_agent_config
from src.utils.exceptions import ConfigError
from tests.conftest import write_yaml


def test_agent_block_loaded_as_is(loaded_config: Path, classic_payload: dict[str, Any]) -> None:
    assert get_config().agent == classic_payload["agent"]


def test_defaults(loaded_config: Path) -> None:
    cfg = get_config()
    assert cfg.credential_type == "default"
    assert cfg.key_vault_name is None and cfg.fiddler_url is None and cfg.fiddler_token is None
    assert cfg.acr_name is None
    assert cfg.image_tag == "latest"
    assert cfg.metadata_service_url == "" and cfg.repo_name == ""


def test_env_values(loaded_config: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ACR_NAME", "myacr")
    monkeypatch.setenv("FOUNDRY_AGENT_IMAGE_TAG", "abc123")
    monkeypatch.setenv("AZURE_CREDENTIAL_TYPE", "Managed_Identity")
    monkeypatch.setenv("METADATA_SERVICE_URL", "https://meta.example/")
    monkeypatch.setenv("REPO_NAME", "agent-repo")
    cfg = get_config()
    assert cfg.acr_name == "myacr"
    assert cfg.image_tag == "abc123"
    assert cfg.credential_type == "managed_identity"
    assert cfg.metadata_service_url == "https://meta.example"
    assert cfg.repo_name == "agent-repo"


def test_fiddler_secrets_come_only_from_key_vault(loaded_config: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KEY_VAULT_NAME", "kv")
    monkeypatch.setenv("FIDDLER_URL", "https://env-is-ignored.example")
    monkeypatch.setenv("FIDDLER_TOKEN", "env-is-ignored")
    monkeypatch.setattr(
        config_module.KeyVaultConfigReader, "load",
        lambda self, names: {"FIDDLER_URL": "https://vault.example", "FIDDLER_TOKEN": f"{self.vault_name}-token"},
    )
    cfg = get_config()
    assert cfg.fiddler_url == "https://vault.example"
    assert cfg.fiddler_token == "kv-token"
    assert cfg.key_vault_name == "kv"


def test_no_key_vault_means_no_fiddler_secrets(loaded_config: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIDDLER_URL", "https://env-is-ignored.example")
    monkeypatch.setenv("FIDDLER_TOKEN", "env-is-ignored")
    cfg = get_config()
    assert cfg.fiddler_url is None and cfg.fiddler_token is None


def test_broken_key_vault_falls_back(loaded_config: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(self: Any, names: Any) -> dict[str, str]:
        raise RuntimeError("vault unreachable")

    monkeypatch.setenv("KEY_VAULT_NAME", "kv")
    monkeypatch.setattr(config_module.KeyVaultConfigReader, "load", broken)
    assert get_config().fiddler_token is None


def test_config_is_cached(loaded_config: Path) -> None:
    assert get_config() is get_config()


def test_key_vault_reader_without_vault() -> None:
    assert KeyVaultConfigReader(None).load(("FIDDLER-TOKEN",)) == {}


@pytest.mark.parametrize("key", ["foundry_project_endpoint", "name", "model", "instruction", "tools"])
def test_required_agent_keys(tmp_path: Path, classic_payload: dict[str, Any], key: str) -> None:
    del classic_payload["agent"][key]
    with pytest.raises(ConfigError, match=key):
        load_agent_config(write_yaml(tmp_path / "c.yaml", classic_payload))


def test_load_agent_config_errors(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_agent_config(tmp_path / "nope.yaml")
    with pytest.raises(ConfigError, match="'agent' block"):
        load_agent_config(write_yaml(tmp_path / "c.yaml", {"other": {}}))
