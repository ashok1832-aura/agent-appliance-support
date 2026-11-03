"""Pipeline step: register the already-pushed image as a Foundry Hosted Agent version and wait until it is active.

    python -m src.agent_deploy

It does not merge config and does not build images. ``deploy()`` never raises — it returns a
result dict; ``__main__`` writes it to deploy_result.json and always exits 0 so the
metadata_update step runs and turns a failed deploy into a failed pipeline.

Inputs:
  agent config  — name, foundry_project_endpoint, Guardrail, metadata_fields (UI payload)
  env           — ACR_NAME, FOUNDRY_AGENT_IMAGE_TAG, KEY_VAULT_NAME (optional, for Fiddler secrets)
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import (
    AgentEndpointProtocol,
    ContainerConfiguration,
    HostedAgentDefinition,
    ProtocolVersionRecord,
    RaiConfig,
)
from azure.identity import DefaultAzureCredential

from src.config.config import get_config
from src.utils.log_helper import get_logger

logger = get_logger(__name__)

# Hand-off file read by src/utils/metadata_update.py.
DEPLOY_RESULT_PATH = "deploy_result.json"

# Hosted-agent container size.
CONTAINER_CPU = "1"
CONTAINER_MEMORY = "2Gi"

# How long to wait for the new version to become active (the container must start and pass readiness).
ACTIVE_TIMEOUT_SECONDS = 600
POLL_INTERVAL_SECONDS = 15

# Foundry limits on version metadata: <=16 keys, key <=64 chars, value <=512 chars.
_MAX_METADATA_KEYS = 16


def _version_metadata(fields: dict[str, Any]) -> dict[str, str] | None:
    if not fields:
        return None
    items = list(fields.items())[:_MAX_METADATA_KEYS]
    return {str(k)[:64]: str(v)[:512] for k, v in items}


def _container_env(cfg: Any) -> dict[str, str]:
    """Env vars for the hosted container. FOUNDRY_* / AGENT_* are reserved — never set them.

    Secrets are never put here: the container reads FIDDLER-URL / FIDDLER-TOKEN from Key Vault
    with its own managed identity (which needs 'Key Vault Secrets User' on the vault).
    """
    env = {"AZURE_CREDENTIAL_TYPE": "managed_identity"}
    if cfg.key_vault_name:
        env["KEY_VAULT_NAME"] = cfg.key_vault_name
    return env


def _wait_until_active(project: Any, agent_name: str, version: str) -> Any:
    """Poll the version until it is active. Raises if it fails or doesn't become active in time."""
    deadline = time.monotonic() + ACTIVE_TIMEOUT_SECONDS
    while True:
        details = project.agents.get_version(agent_name=agent_name, agent_version=version)
        status = str(getattr(details.status, "value", details.status) or "").lower()
        logger.info("🔍 Agent %s version %s status: %s", agent_name, version, status or "unknown")
        if status == "active":
            return details
        if status == "failed":
            # Foundry puts the reason on the version: {"code": "ImageError", "message": "Container image not found…"}.
            error = details.get("error") or {}
            raise RuntimeError(f"Agent {agent_name} version {version} failed to provision: "
                               f"{error.get('code', 'unknown')}: {error.get('message', 'no error details')}")
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Agent {agent_name} version {version} not active after {ACTIVE_TIMEOUT_SECONDS}s.")
        time.sleep(POLL_INTERVAL_SECONDS)


def deploy() -> dict[str, str]:
    """Create a new hosted-agent version. Returns {"status": "deployed"|"failed", ...}."""
    try:
        cfg = get_config()

        agent = cfg.agent
        agent_name = agent["name"]
        if not cfg.acr_name:
            raise RuntimeError("ACR_NAME is not set — it names the registry the image was pushed to.")
        endpoint = agent["foundry_project_endpoint"]
        image = f"{cfg.acr_name}.azurecr.io/{agent_name}:{cfg.image_tag}"

        rai_policy_id = (agent.get("Guardrail") or {}).get("rai_policy_resource_id")
        if rai_policy_id:
            logger.info("🔍 Attaching guardrail (RAI policy): %s", rai_policy_id)
        else:
            logger.info("⚠️ No Guardrail.rai_policy_resource_id — deploying without a guardrail")

        project = AIProjectClient(endpoint=endpoint, credential=DefaultAzureCredential(), allow_preview=True)
        version = project.agents.create_version(
            agent_name=agent_name,
            definition=HostedAgentDefinition(
                protocol_versions=[ProtocolVersionRecord(protocol=AgentEndpointProtocol.RESPONSES, version="1.0.0")],
                cpu=CONTAINER_CPU,
                memory=CONTAINER_MEMORY,
                container_configuration=ContainerConfiguration(image=image),
                environment_variables=_container_env(cfg),
                rai_config=RaiConfig(rai_policy_name=rai_policy_id) if rai_policy_id else None,
            ),
            metadata=_version_metadata(agent.get("metadata_fields") or {}),
        )
        logger.info("✅ Registered hosted agent %s version %s (image=%s)", version.name, version.version, image)

        version = _wait_until_active(project, agent_name, str(version.version))
        logger.info("✅ Agent %s version %s is active", version.name, version.version)

        principal_id = getattr(getattr(version, "instance_identity", None), "principal_id", None)
        if principal_id:
            logger.info(
                "🔑 Agent identity object id (grant it 'Search Index Data Reader' on the search service and "
                "'Key Vault Secrets User' on the vault): %s", principal_id,
            )

        return {"status": "deployed", "resource_name": str(version.name), "endpoint": endpoint,
                "foundry_version": str(version.version)}
    except Exception as exc:
        logger.error("❌ Deployment to Foundry failed: %s", exc)
        return {"status": "failed", "error": type(exc).__name__, "detail": str(exc)}


def main() -> int:
    result = deploy()
    path = Path(DEPLOY_RESULT_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result), encoding="utf-8")
    logger.info("✅ Wrote deploy result to %s (status=%s)", path, result["status"])
    return 0  # always 0 — metadata_update reports the real outcome


if __name__ == "__main__":
    sys.exit(main())
