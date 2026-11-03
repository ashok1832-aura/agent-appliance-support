"""Container entry point — builds the agent from the baked-in config and serves it on Foundry.

    python -m src.main

Serves the Foundry Responses protocol on port 8088 via ResponsesHostServer. It only READS
config/yaml-config/agent.yaml (rendered from the UI payload at scaffold time, baked into the image).
"""

from __future__ import annotations

from typing import Any

from agent_framework_foundry_hosting import ResponsesHostServer

from src.agent.single_agent_builder import SingleAgentBuilder
from src.config.config import get_config
from src.observability import fiddler
from src.utils.log_helper import get_logger

logger = get_logger(__name__)


def build_agent() -> Any:
    """Load config, start observability, and build the hosted agent."""
    get_config()  # load + validate config before anything else

    # Tracing must be wired before the agent is built so every invocation is instrumented.
    # Each turn's spans ship to Fiddler when the turn's root span ends (common/ Layer 1).
    fiddler.setup_tracing()

    return SingleAgentBuilder().build_agent()


def main() -> None:
    try:
        agent = build_agent()
    except Exception as exc:
        logger.error("❌ Failed to build agent: %s", exc, exc_info=True)
        raise
    logger.info("▶️  Starting ResponsesHostServer (port 8088)")
    ResponsesHostServer(agent).run()


if __name__ == "__main__":
    main()
