"""Pick how Ask answers: the compact engine for tiny local models, the tool-calling agent for everything else.

ASK_ENGINE (or the ``ask_engine`` setting) is "auto" (default), "compact" or "agent". Auto uses the compact engine when
the provider says its model is tiny (under 1B parameters); Claude and larger local models keep the agent.
"""
from __future__ import annotations

from typing import Any

from .. import settings_store
from . import agent, compact


def choose(provider: Any, engine: str | None = None) -> str:
    engine = engine or settings_store.ask_engine()
    if engine in ("compact", "agent"):
        return engine if engine == "agent" or hasattr(provider, "plan") else "agent"
    return "compact" if getattr(provider, "tiny", False) and hasattr(provider, "plan") else "agent"


def ask(question: str, mode: str, provider: Any, history: list[dict[str, Any]] | None = None, on_event: agent.Emit | None = None,
        hint: str | None = None, retry_of: str | None = None, engine: str | None = None) -> dict[str, Any]:
    run = compact.ask if choose(provider, engine) == "compact" else agent.ask
    return run(question, mode, provider, history, on_event, hint=hint, retry_of=retry_of)
