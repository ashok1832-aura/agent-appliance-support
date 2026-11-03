"""The scaffold-time template must turn the UI payload into the config the agent reads."""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

_TEMPLATE_DIR = Path(__file__).resolve().parents[2] / "config" / "yaml_config_template"

# The template only exists in aura-scaffolder-templates — the scaffolder renders it and removes it
# from generated repos, so these tests are skipped there.
pytestmark = pytest.mark.skipif(not _TEMPLATE_DIR.exists(), reason="scaffold template not present")
_LIFTED = ("Observability", "Guardrail", "metadata_fields")


def _ui_payload(config: dict[str, Any]) -> dict[str, Any]:
    """The UI payload for a rendered config: Observability / Guardrail / metadata_fields at top level."""
    agent = copy.deepcopy(config["agent"])
    payload: dict[str, Any] = {"scaffold_type": "singleagent", "description": "Spec assistant"}
    for key in _LIFTED:
        if key in agent:
            payload[key] = agent.pop(key)
    payload["agent"] = agent
    payload["repo_details"] = {"repo_name": "agent-x", "owner": "org", "branch_name": "main"}
    return payload


def _substitute(node: Any, context: dict[str, Any]) -> Any:
    if isinstance(node, dict):
        return {key: _substitute(value, context) for key, value in node.items()}
    if isinstance(node, list):
        return [_substitute(item, context) for item in node]
    if isinstance(node, str) and (match := re.fullmatch(r"\$\{([A-Za-z0-9_.]+)\}", node)):
        value: Any = context
        for part in match.group(1).split("."):
            value = value.get(part) if isinstance(value, dict) else None
        return value
    return node


def _render(payload: dict[str, Any]) -> dict[str, Any]:
    """Render like the scaffolder: it lifts Observability / Guardrail / metadata_fields into the
    `context` block, parses the template as YAML and replaces each whole-value ${key} with that
    key's value from the context (type preserved; missing → null)."""
    render = yaml.safe_load((_TEMPLATE_DIR / "render.yaml").read_text(encoding="utf-8"))["renders"][0]
    context = dict(payload[render["context"]])
    for key in _LIFTED:
        if key in payload:
            context.setdefault(key, payload[key])
    template = yaml.safe_load((_TEMPLATE_DIR / render["template"]).read_text(encoding="utf-8"))
    result: dict[str, Any] = _substitute(template, context)
    return result


def test_render_declares_one_output() -> None:
    render = yaml.safe_load((_TEMPLATE_DIR / "render.yaml").read_text(encoding="utf-8"))
    assert render["renders"] == [
        {"template": "agent.yaml", "output": "config/yaml-config/agent.yaml", "context": "agent"}
    ]


def test_ui_payload_renders_to_agent_config(classic_payload: dict[str, Any], agentic_payload: dict[str, Any]) -> None:
    for config in (classic_payload, agentic_payload):
        assert _render(_ui_payload(config)) == config


def test_kb_tool_is_rendered_verbatim(classic_payload: dict[str, Any]) -> None:
    rendered = _render(_ui_payload(classic_payload))
    assert rendered["agent"]["tools"] == classic_payload["agent"]["tools"]


def test_missing_optional_blocks_render_as_null(classic_payload: dict[str, Any]) -> None:
    payload = _ui_payload(classic_payload)
    for key in _LIFTED:
        payload.pop(key)
    rendered = _render(payload)["agent"]
    assert rendered["Observability"] is None and rendered["Guardrail"] is None and rendered["metadata_fields"] is None
