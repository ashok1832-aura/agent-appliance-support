"""Pipeline step: register an ``in_progress`` version record with the metadata service.

    python -m src.utils.metadata_create

Writes {agent_id, version_id} to METADATA_IDS_PATH for metadata_update. Always exits 0 —
a metadata outage must not block a deploy.

Settings: METADATA_SERVICE_URL, REPO_NAME (via get_config())
Agent config: name, description, metadata_fields, full config (spec)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from src.config.config import get_config
from src.utils import metadata_client
from src.utils.log_helper import get_logger

logger = get_logger(__name__)

SCAFFOLD_TYPE = "singleagent"
# Hand-off file read by src/utils/metadata_update.py.
METADATA_IDS_PATH = "metadata_ids.json"


def build_registration(repo_name: str) -> dict[str, Any]:
    """The POST /agents body for this single agent. The service derives agent_id from
    workspace_id + project_id + the agent name (display_name)."""
    cfg = get_config()
    return {
        "repo_name": repo_name,
        "display_name": cfg.agent["name"],
        "workspace_id": cfg.agent.get("workspace_id", ""),
        "project_id": cfg.agent.get("project_id", ""),
        "description": cfg.agent.get("description", ""),
        "scaffold_type": SCAFFOLD_TYPE,
        "multiagent": False,
        "spec": {"agent": cfg.agent},
        "metadata_fields": cfg.agent.get("metadata_fields") or {},
    }


def register(repo_name: str) -> tuple[str, str]:
    """POST the registration; returns (agent_id, version_id) or ("", "")."""
    url = metadata_client.service_url()
    if not url:
        logger.warning("⚠️ METADATA_SERVICE_URL not set — skipping metadata registration")
        return "", ""
    body = build_registration(repo_name)
    missing = [key for key in ("workspace_id", "project_id") if not body[key]]
    if missing:
        logger.warning("⚠️ agent config has no %s — skipping metadata registration (it is part of the agent_id)",
                       " / ".join(missing))
        return "", ""

    data = metadata_client.post(f"{url}/agents", body)
    if not data:
        return "", ""
    agent_id, version_id = str(data.get("agent_id", "")), str(data.get("version_id", ""))
    logger.info("✅ Registered with metadata service: agent_id=%s version_id=%s", agent_id, version_id)
    return agent_id, version_id


def main() -> int:
    try:
        agent_id, version_id = register(get_config().repo_name)
    except Exception as exc:
        logger.warning("⚠️ Metadata registration skipped: %s", exc)
        agent_id, version_id = "", ""

    ids_path = Path(METADATA_IDS_PATH)
    ids_path.parent.mkdir(parents=True, exist_ok=True)
    ids_path.write_text(json.dumps({"agent_id": agent_id, "version_id": version_id}), encoding="utf-8")
    logger.info("✅ Wrote metadata ids to %s", ids_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
