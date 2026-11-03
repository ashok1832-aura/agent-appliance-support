"""The one canonical config module — every other file imports ``get_config`` from here; nothing outside
this module reads ``os.environ`` directly.

  * ``agent`` — the rendered agent config (config/yaml-config/agent.yaml): the agent, its KB tool,
    Observability, Guardrail and metadata_fields, exactly as the UI sent them.
  * Fiddler secrets (FIDDLER-URL / FIDDLER-TOKEN) — read ONLY from Azure Key Vault (``config_reader.py``,
    via KEY_VAULT_NAME), never from environment variables. No KEY_VAULT_NAME → Fiddler stays off.
  * other settings — a process environment variable / ``.env`` entry, else the defaults below.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from dotenv import load_dotenv

from src.config.config_reader import KeyVaultConfigReader, load_agent_config
from src.utils.log_helper import get_logger

load_dotenv()  # safe no-op if .env doesn't exist — never required outside local dev

logger = get_logger(__name__)

_KEY_VAULT_SECRETS = ("FIDDLER-URL", "FIDDLER-TOKEN")


@dataclass(frozen=True)
class Config:
    agent: dict[str, Any]
    credential_type: str  # cli (local) | managed_identity (hosted) | default
    key_vault_name: str | None
    fiddler_url: str | None
    fiddler_token: str | None
    foundry_session_id: str | None  # set by Foundry in the hosted container (one per session)
    acr_name: str | None
    image_tag: str
    metadata_service_url: str
    repo_name: str


@lru_cache
def get_config() -> Config:
    key_vault_name = os.environ.get("KEY_VAULT_NAME") or None
    try:
        secrets = KeyVaultConfigReader(key_vault_name).load(_KEY_VAULT_SECRETS)
    except Exception:
        # A reachable-but-broken vault shouldn't take the agent down — Fiddler just stays off.
        logger.exception("config: failed to load Fiddler secrets from Key Vault — Fiddler stays off")
        secrets = {}

    def get(name: str, default: str | None = None) -> str | None:
        return os.environ.get(name) or default

    return Config(
        agent=load_agent_config(get("AGENT_CONFIG_PATH") or "config/yaml-config/agent.yaml"),
        credential_type=(get("AZURE_CREDENTIAL_TYPE") or "default").lower(),
        key_vault_name=key_vault_name,
        fiddler_url=secrets.get("FIDDLER_URL"),
        fiddler_token=secrets.get("FIDDLER_TOKEN"),
        foundry_session_id=get("FOUNDRY_AGENT_SESSION_ID"),
        acr_name=get("ACR_NAME"),
        image_tag=get("FOUNDRY_AGENT_IMAGE_TAG") or "latest",
        metadata_service_url=(get("METADATA_SERVICE_URL") or "").rstrip("/"),
        repo_name=get("REPO_NAME") or "",
    )
