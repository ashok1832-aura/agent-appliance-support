"""Pipeline step: report the deploy outcome to the metadata service.

    python -m src.utils.metadata_update

Reads metadata_ids.json (from metadata_create) and deploy_result.json (from agent_deploy),
PATCHes the version record, and exits 0 if deployed / 1 if not — this is the step that makes
a failed deploy fail the pipeline.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from src.agent_deploy import DEPLOY_RESULT_PATH
from src.utils import metadata_client
from src.utils.log_helper import get_logger
from src.utils.metadata_create import METADATA_IDS_PATH

logger = get_logger(__name__)


def _read_json(path: str) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def status_payload(result: dict[str, Any]) -> dict[str, Any]:
    if result.get("status") == "deployed":
        return {
            "status": "deployed",
            "resource_name": result.get("resource_name", ""),
            "endpoint": result.get("endpoint", ""),
            "foundry_version": result.get("foundry_version", ""),
        }
    return {"status": "failed", "error": result.get("error", ""), "detail": result.get("detail", "")}


def main() -> int:
    try:
        result = _read_json(DEPLOY_RESULT_PATH)
    except Exception as exc:
        logger.error("❌ Cannot read deploy result: %s", exc)
        return 1

    try:
        ids = _read_json(METADATA_IDS_PATH)
    except Exception as exc:
        logger.warning("⚠️ Cannot read metadata ids: %s", exc)
        ids = {}

    url, agent_id, version_id = metadata_client.service_url(), ids.get("agent_id"), ids.get("version_id")
    if url and agent_id and version_id:
        payload = status_payload(result)
        ok = metadata_client.patch(f"{url}/agents/{agent_id}/versions/{version_id}", payload)
        logger.info("%s Metadata status → %s", "✅" if ok else "❌", payload["status"])
    else:
        logger.warning("⚠️ Metadata update skipped — service URL or ids unavailable")

    return 0 if result.get("status") == "deployed" else 1


if __name__ == "__main__":
    sys.exit(main())
