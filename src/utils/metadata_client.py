"""HTTP transport for the AURA Agent Metadata Service — retries, never raises."""

from __future__ import annotations

import time
from typing import Any

import requests

from src.config.config import get_config
from src.utils.log_helper import get_logger

logger = get_logger(__name__)

_MAX_ATTEMPTS = 3
_TIMEOUT_SECONDS = 30


def service_url() -> str:
    return get_config().metadata_service_url


def _send(method: str, endpoint: str, payload: dict[str, Any]) -> requests.Response | None:
    headers = {"Content-Type": "application/json"}
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        try:
            response = requests.request(method, endpoint, json=payload, headers=headers, timeout=_TIMEOUT_SECONDS)
            response.raise_for_status()
            return response
        except Exception as exc:
            if attempt == _MAX_ATTEMPTS:
                logger.error("❌ %s %s failed after %d attempts: %s", method, endpoint, attempt, exc)
                return None
            wait = 2**attempt
            logger.warning("⚠️ %s attempt %d/%d failed: %s — retrying in %ds", method, attempt, _MAX_ATTEMPTS, exc, wait)
            time.sleep(wait)
    return None


def post(endpoint: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    response = _send("POST", endpoint, payload)
    return None if response is None else response.json()  # type: ignore[no-any-return]


def patch(endpoint: str, payload: dict[str, Any]) -> bool:
    return _send("PATCH", endpoint, payload) is not None
