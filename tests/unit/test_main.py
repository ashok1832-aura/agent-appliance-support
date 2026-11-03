from __future__ import annotations

from pathlib import Path

import pytest

from src import main as entry
from src.observability import fiddler


def test_build_agent_wires_tracing_before_the_agent(loaded_config: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    order: list[str] = []
    monkeypatch.setattr(entry.fiddler, "setup_tracing", lambda: order.append("tracing") or True)

    class FakeBuilder:
        def build_agent(self) -> str:
            order.append("build")
            return "agent"

    monkeypatch.setattr(entry, "SingleAgentBuilder", FakeBuilder)

    assert entry.build_agent() == "agent"
    assert order == ["tracing", "build"]  # tracing before the agent exists


def test_fiddler_hook_is_a_noop_without_fiddler(loaded_config: Path) -> None:
    # No Key Vault configured: setup must quietly report "off", never raise.
    assert fiddler.setup_tracing() is False
