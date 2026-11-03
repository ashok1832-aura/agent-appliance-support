"""The evaluators an experiment scores with. See common/README.md § "Layer 2 — Evaluation"."""

from __future__ import annotations

import logging
import time
from http import HTTPStatus
from typing import Any

from fiddler_evals import RegexSearch
from fiddler_evals.evaluators import (
    AnswerRelevance,
    Coherence,
    Conciseness,
    ContextRelevance,
    CustomJudge,
    RAGFaithfulness,
)

from common.shared.log_helper import get_logger

logger = get_logger(__name__)

# Correctness against the dataset's expected answer (e.g. ``answer_should``) — the only judge
# that reads it.
_CORRECTNESS_PROMPT = """You are grading a support assistant's answer against the expected answer.

Question: {{ question }}
Expected answer (what a correct reply must say or do): {{ expected }}
Assistant's answer: {{ answer }}

The answer is correct if it says or does everything the expected answer requires and contradicts
none of it. Extra accurate detail is fine. If the expected answer says the assistant should decline
or say it has no information, the answer is correct only if it does so without inventing steps."""

_CORRECTNESS_FIELDS = {
    "correctness": {"type": "boolean", "description": "True if the answer meets the expected answer."},
    "correctness_reason": {"type": "string", "description": "One sentence explaining the verdict."},
}

# The SDK logs each failed judge call; quiet while the warm-up waits out a cold judge.
_SDK_LOGGERS = ("fiddler_evals.libs.http_client", "fiddler_evals.decorators")
_WARM_UP_SECONDS = 600


def _correctness_inputs(row: dict[str, Any]) -> dict[str, str]:
    """Question, expected answer and the agent's answer for one dataset row."""
    return {
        "question": " ".join(str(v) for v in (row.get("inputs") or {}).values()),
        "expected": " ".join(str(v) for v in (row.get("expected_outputs") or {}).values()),
        "answer": str((row.get("outputs") or {}).get("answer", "")),
    }


def judge_settings(observability: dict[str, Any]) -> dict[str, str] | None:
    """{model, credential} from agent.yaml's Observability block, or None when no judge is configured —
    Fiddler rejects a model name without ``provider/``."""
    model = observability.get("Evaluator_Model") or ""
    credential = observability.get("Evaluator_Credential") or ""
    return {"model": model, "credential": credential} if credential and "/" in model else None


def build_evaluator_list(judge: dict[str, str] | None) -> list[Any]:
    """The citation regex always; the LLM judges when a judge model is configured."""
    evaluators: list[Any] = [
        RegexSearch(r"(?i)sources?:", score_name="has_citation", score_fn_kwargs_mapping={"output": "answer"}),
    ]
    if judge is None:
        logger.info("No judge (Observability.Evaluator_Model as provider/model + Evaluator_Credential) "
                    "— running only the citation check.")
        return evaluators
    return evaluators + [
        AnswerRelevance(**judge),
        Conciseness(**judge),
        Coherence(**judge),
        ContextRelevance(**judge),
        RAGFaithfulness(**judge),
        CustomJudge(**judge, prompt_template=_CORRECTNESS_PROMPT, output_fields=_CORRECTNESS_FIELDS,
                    score_fn_kwargs_mapping={"inputs": _correctness_inputs}),
    ]


def warm_up_judge(judge_config: dict[str, str] | None) -> None:
    """Wait (up to 10 min) until the judge model answers before scoring — Fiddler's gateway unloads
    an idle model, and each call times out (504) until it has loaded again."""
    if judge_config is None:
        return
    model = judge_config["model"]
    judge = Coherence(**judge_config)
    loggers = [logging.getLogger(name) for name in _SDK_LOGGERS]
    levels = [lg.level for lg in loggers]
    for lg in loggers:
        lg.setLevel(logging.CRITICAL)
    started = time.monotonic()
    try:
        while True:
            try:
                judge.score(prompt="Is the sky blue on a clear day?", response="Yes.")
                logger.info("✅ Judge model %s ready (%.0fs)", model, time.monotonic() - started)
                return
            except Exception as exc:  # noqa: BLE001 - reported below
                loading = getattr(exc, "status_code", None) == HTTPStatus.GATEWAY_TIMEOUT
                if not loading or time.monotonic() - started > _WARM_UP_SECONDS:
                    logger.warning("⚠️ Judge model %s not ready: %s", model, exc)
                    return
                logger.info("⏳ Judge model %s is loading…", model)
    finally:
        for lg, level in zip(loggers, levels, strict=True):
            lg.setLevel(level)
