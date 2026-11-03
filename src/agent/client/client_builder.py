"""Azure credential + Foundry chat client for the agent.

One credential per process, chosen by AZURE_CREDENTIAL_TYPE:

| AZURE_CREDENTIAL_TYPE | Class                       | Where                          |
|-----------------------|-----------------------------|--------------------------------|
| cli                   | AzureCliCredential          | local dev (`az login`)         |
| managed_identity      | ManagedIdentityCredential   | Foundry hosted agent (deploy)  |
| default (or unset)    | DefaultAzureCredential      | anything else                  |

The same credential is used by the model client and both knowledge-base tools, so they all
authenticate as one identity — on Foundry that is the per-agent managed identity.
"""

from __future__ import annotations

from typing import Any

from agent_framework.foundry import FoundryChatClient
from azure.identity import AzureCliCredential, DefaultAzureCredential, ManagedIdentityCredential

from src.config.config import get_config
from src.utils.exceptions import ConfigError
from src.utils.log_helper import get_logger

logger = get_logger(__name__)

_credential: Any = None


def get_credential() -> Any:
    """Return the cached sync TokenCredential, creating it on first use."""
    global _credential
    if _credential is None:
        classes: dict[str, Any] = {
            "cli": AzureCliCredential,
            "managed_identity": ManagedIdentityCredential,
            "default": DefaultAzureCredential,
        }
        kind = get_config().credential_type
        _credential = classes.get(kind, DefaultAzureCredential)()
        logger.info("✅ Azure credential: %s", type(_credential).__name__)
    return _credential


def reset_credential() -> None:
    """Drop the cached credential (tests)."""
    global _credential
    _credential = None


def build_client(model: str) -> Any:
    """Return a FoundryChatClient for *model* (a deployment name in the Foundry project).

    The model comes from the payload's ``agent.model`` — there is no env/default fallback.
    """
    if not model:
        raise ConfigError("agent.model is required — it is supplied by the UI payload.")

    endpoint = get_config().agent["foundry_project_endpoint"]
    client = FoundryChatClient(project_endpoint=endpoint, model=model, credential=get_credential())
    logger.info("✅ FoundryChatClient ready (endpoint=%s, model=%s)", endpoint, model)
    return client
