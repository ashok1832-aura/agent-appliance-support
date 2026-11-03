"""Dataset loading for the deploy-time eval runner. See common/README.md § "Layer 2 — Evaluation"
§ "Dataset source priority" and § "Column detection".
"""

from __future__ import annotations

import io
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pandas as pd
from azure.identity import DefaultAzureCredential
from azure.storage.blob import BlobClient

from common.shared.log_helper import get_logger

logger = get_logger(__name__)

_QUESTION_COLUMNS = ("question", "query", "input", "prompt")
_EXPECTED_COLUMNS = (
    "answer_should", "expected", "expected_output",
    "ground_truth", "reference", "answer",
)


def parse_blob_url(url: str) -> tuple[str, str, str]:
    """Split an Azure Blob URL into ``(account_url, container, blob_path)``."""
    parsed = urlparse(url)
    if parsed.scheme not in ("https", "http") or not parsed.netloc:
        raise ValueError(f"Not an Azure Blob URL: {url!r}")
    account_url = f"{parsed.scheme}://{parsed.netloc}"
    container, _, blob = parsed.path.lstrip("/").partition("/")
    if not container or not blob:
        raise ValueError(f"Missing container or blob in URL: {url!r}")
    return account_url, container, blob


def detect_columns(columns: list[str]) -> tuple[str, str | None]:
    """Return (question_column, expected_column|None) using canonical names
    first; falls back to first column when nothing matches question.
    """
    lower = {c.lower(): c for c in columns}
    question = next((lower[c] for c in _QUESTION_COLUMNS if c in lower), None) or (columns[0] if columns else None)
    if question is None:
        raise ValueError("Dataset has no columns")
    expected = next(
        (lower[c] for c in _EXPECTED_COLUMNS if c in lower and lower[c] != question),
        None,
    )
    return question, expected


def load_dataframe(blob_url: str | None) -> tuple[Any, str]:
    """Return (dataframe, name_stem): a local CSV path given as CLI arg wins, else the Azure Blob URL
    (agent.yaml's Observability.Evaluation).
    """
    if len(sys.argv) > 1:
        path = Path(sys.argv[1])
        logger.info("📄 Loading dataset from CLI path: %s", path)
        return pd.read_csv(path), path.stem

    if blob_url:
        account_url, container, blob = parse_blob_url(blob_url)
        logger.info("📄 Loading dataset from blob: %s/%s", container, blob)
        client = BlobClient(
            account_url=account_url, container_name=container, blob_name=blob,
            credential=DefaultAzureCredential(),
        )
        return pd.read_csv(io.BytesIO(client.download_blob().readall())), Path(blob).stem

    raise SystemExit("No evaluation dataset. Pass a CSV path arg, or set Observability.Evaluation in agent.yaml.")
