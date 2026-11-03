"""Readers behind ``src/config/config.py``.

``KeyVaultConfigReader`` loads this agent's secrets from Azure Key Vault, so the pipeline and the
hosted agent manage secrets centrally instead of as plain environment variables. Auth is the
standard ``DefaultAzureCredential`` chain (the agent's managed identity when hosted), no static keys.
Returns {} when KEY_VAULT_NAME is unset, so local dev/tests never touch Key Vault.

Required RBAC (when KEY_VAULT_NAME is set): 'Key Vault Secrets User' on the vault.

``load_agent_config`` reads the rendered agent config (config/yaml-config/agent.yaml).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from azure.identity import DefaultAzureCredential
from azure.keyvault.secrets import SecretClient

from src.utils.exceptions import ConfigError
from src.utils.log_helper import get_logger

logger = get_logger(__name__)

_REQUIRED_AGENT_KEYS = ("foundry_project_endpoint", "name", "model", "instruction", "tools")


class KeyVaultConfigReader:
    """Fetches the named secrets from one Key Vault. Secret ``FIDDLER-URL`` becomes setting ``FIDDLER_URL``."""

    def __init__(self, vault_name: str | None) -> None:
        self.vault_name = vault_name

    def load(self, secret_names: tuple[str, ...]) -> dict[str, str]:
        """Return {SETTING_NAME: value} for every named secret that exists. {} when no vault is set."""
        if not self.vault_name:
            return {}

        vault_url = f"https://{self.vault_name}.vault.azure.net"
        client = SecretClient(vault_url=vault_url, credential=DefaultAzureCredential())
        config: dict[str, str] = {}
        for name in secret_names:
            value = client.get_secret(name).value
            if value:
                config[name.replace("-", "_")] = value

        logger.info("✅ Loaded %d secret(s) from Key Vault '%s'", len(config), self.vault_name)
        return config


def load_agent_config(path: str | Path) -> dict[str, Any]:
    """Read the rendered agent config and return its ``agent`` block; fail fast on missing keys."""
    resolved = Path(path)
    if not resolved.exists():
        logger.error("❌ Agent config not found: %s", resolved)
        raise FileNotFoundError(f"Agent config not found: {resolved}")
    with resolved.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    agent = data.get("agent")
    if not isinstance(agent, dict):
        raise ConfigError(f"Agent config {resolved} has no 'agent' block")
    missing = [key for key in _REQUIRED_AGENT_KEYS if not agent.get(key)]
    if missing:
        raise ConfigError(f"Agent config {resolved} is missing required key(s): {missing}")
    return agent
