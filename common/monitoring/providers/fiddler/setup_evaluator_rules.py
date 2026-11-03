"""Attach Fiddler Evaluator Rules to the agent's Application (Layer 3). Fiddler then scores every
live span server-side. See common/README.md § "Layer 3 — Monitoring".

    python -m common.monitoring.providers.fiddler.setup_evaluator_rules
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from collections import Counter
from typing import Any

from common.evaluation.providers.fiddler.evaluators import judge_settings
from common.observability.providers.fiddler.setup_observability import provision_fiddler_entities
from common.shared.log_helper import get_logger
from src.config.config import get_config

logger = get_logger(__name__)

# Evaluator type → how its inputs map onto the span. Safety reads the latest user message alone
# (gen_ai.llm.input.user, set by Layer 1): the semantic "input" is the whole conversation.
RULES: dict[str, dict[str, Any]] = {
    "ftl_prompt_safety": {"mapped_input_keys": {"text": "fiddler.contents.gen_ai.llm.input.user"}},
    "sentiment_analysis": {"mapped_semantic_names": {"text": "output"}},
    "pii_detection": {"mapped_semantic_names": {"text": "output"}},
    "ftl_response_faithfulness": {"mapped_semantic_names": {"context": "retrieval_context", "response": "output"}},
    "coherence": {"mapped_semantic_names": {"prompt": "input", "response": "output"}},
    "conciseness": {"mapped_semantic_names": {"response": "output"}},
    "rag_faithfulness": {"mapped_semantic_names": {
        "user_query": "input", "retrieved_documents": "retrieval_context", "rag_response": "output"}},
}
JUDGE_RULES = {"coherence", "conciseness", "rag_faithfulness"}  # need an LLM judge


def fiddler_request(method: str, url: str, token: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """One JSON call to the Fiddler REST API."""
    request = urllib.request.Request(
        url, method=method, data=json.dumps(body).encode() if body else None,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read() or b"{}")  # type: ignore[no-any-return]


def provision_evaluator_rules(
    *, fiddler_url: str, fiddler_token: str, application_id: str, agent_name: str, judge_ready: bool,
) -> dict[str, str]:
    """Create each rule once; a rule that already exists (HTTP 409) is left as it is."""
    base_url = fiddler_url.rstrip("/")
    evaluators = fiddler_request("GET", f"{base_url}/v3/evaluators?limit=200", fiddler_token)["data"]["items"]
    evaluator_ids: dict[str, str] = {}
    for evaluator in evaluators:
        evaluator_ids.setdefault(evaluator["enrichment_name"], evaluator["id"])

    results: dict[str, str] = {}
    for evaluator_type, mapping in RULES.items():
        if evaluator_type in JUDGE_RULES and not judge_ready:
            results[evaluator_type] = "no_judge"
            continue
        if evaluator_type not in evaluator_ids:
            logger.warning("⚠️ No %s evaluator on the Fiddler tenant — rule skipped", evaluator_type)
            results[evaluator_type] = "no_evaluator"
            continue
        body = {"name": f"{agent_name}-{evaluator_type}", "application_id": application_id,
                "evaluator_id": evaluator_ids[evaluator_type], **mapping}
        try:
            fiddler_request("POST", f"{base_url}/v3/evaluator-rules", fiddler_token, body)
            results[evaluator_type] = "created"
        except urllib.error.HTTPError as exc:
            if exc.code != 409:
                logger.error("❌ %s rule failed: HTTP %d %s", evaluator_type, exc.code, exc.read()[:400])
            results[evaluator_type] = "exists" if exc.code == 409 else "error"
    return results


def main() -> int:
    # Agent settings from agent.yaml; Fiddler URL/token from Key Vault (KEY_VAULT_NAME).
    cfg = get_config()
    if not cfg.fiddler_url or not cfg.fiddler_token:
        logger.error("Fiddler URL/token not loaded from Key Vault (KEY_VAULT_NAME) — cannot provision evaluator rules.")
        return 1
    agent_name = cfg.agent["name"]
    application_id = provision_fiddler_entities(
        fiddler_url=cfg.fiddler_url, fiddler_token=cfg.fiddler_token, agent_name=agent_name,
    )
    results = provision_evaluator_rules(
        fiddler_url=cfg.fiddler_url, fiddler_token=cfg.fiddler_token, application_id=application_id,
        agent_name=agent_name, judge_ready=judge_settings(cfg.agent.get("Observability") or {}) is not None,
    )
    logger.info("📊 Evaluator rules: %s", dict(Counter(results.values())))
    return 0 if "error" not in results.values() else 1


if __name__ == "__main__":
    sys.exit(main())
