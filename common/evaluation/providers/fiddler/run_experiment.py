"""Run a Fiddler experiment over the ground-truth dataset against the deployed agent (Layer 2).
See common/README.md § "Layer 2 — Evaluation".

    python -m common.evaluation.providers.fiddler.run_experiment [path/to/local.csv]
"""

from __future__ import annotations

import logging
import sys
from typing import Any

from fiddler_evals import Dataset, evaluate

from common.evaluation.providers.fiddler.dataset_loader import detect_columns, load_dataframe
from common.evaluation.providers.fiddler.evaluators import build_evaluator_list, judge_settings, warm_up_judge
from common.evaluation.providers.fiddler.invoke_agent import invoke_agent_with_context, make_agent_client
from common.observability.providers.fiddler.setup_observability import provision_fiddler_entities
from common.shared.log_helper import get_logger
from src.config.config import get_config

logger = get_logger(__name__)

# The Azure SDKs log every HTTP request and credential probe at INFO; keep only their warnings.
logging.getLogger("azure").setLevel(logging.WARNING)


def main() -> int:
    # Agent settings from agent.yaml; Fiddler URL/token from Key Vault (KEY_VAULT_NAME).
    cfg = get_config()
    if not cfg.fiddler_url or not cfg.fiddler_token:
        logger.error("Fiddler URL/token not loaded from Key Vault (KEY_VAULT_NAME) — cannot run the evaluation.")
        return 1
    agent_name = cfg.agent["name"]
    observability = cfg.agent.get("Observability") or {}
    judge = judge_settings(observability)
    application_id = provision_fiddler_entities(
        fiddler_url=cfg.fiddler_url, fiddler_token=cfg.fiddler_token, agent_name=agent_name,
    )

    df, stem = load_dataframe(observability.get("Evaluation"))
    question_col, expected_col = detect_columns(list(df.columns))
    logger.info("🔎 Dataset '%s': %d rows (question=%s, expected=%s)", stem, len(df), question_col, expected_col)

    dataset = Dataset.get_or_create(
        name=f"{agent_name}-{stem}", application_id=application_id, description=f"Ground-truth dataset '{stem}'.",
    )
    if not list(dataset.get_items()):
        expected_cols = [expected_col] if expected_col else []
        dataset.insert_from_pandas(
            df, input_columns=[question_col], expected_output_columns=expected_cols or None,
            metadata_columns=[c for c in df.columns if c not in [question_col, *expected_cols]] or None,
        )
        logger.info("Inserted %d items into dataset %s.", len(df), dataset.name)

    client = make_agent_client(cfg.agent["foundry_project_endpoint"], agent_name)

    def task(inputs: dict[str, Any], extras: dict[str, Any], metadata: dict[str, Any]) -> dict[str, Any]:  # noqa: ARG001
        answer, retrieved_documents = invoke_agent_with_context(inputs[question_col], client)
        return {"answer": answer, "retrieved_documents": retrieved_documents}

    warm_up_judge(judge)
    result = evaluate(
        dataset=dataset,
        task=task,
        evaluators=build_evaluator_list(judge),
        name_prefix=f"{agent_name}-experiment",
        score_fn_kwargs_mapping={
            "user_query": lambda x: x["inputs"][question_col],
            "prompt": lambda x: x["inputs"][question_col],
            "response": "answer",
            "rag_response": "answer",
            "retrieved_documents": "retrieved_documents",
        },
        max_workers=1,
    )

    logger.info("✅ Experiment: %s (id=%s)", result.experiment.name, result.experiment.id)
    for scored in result.results:
        for score in scored.scores:
            logger.info("  item=%s %s=%s status=%s", scored.experiment_item.dataset_item_id, score.name,
                        score.value if score.value is not None else score.label, score.status)
    return 0


if __name__ == "__main__":
    sys.exit(main())
