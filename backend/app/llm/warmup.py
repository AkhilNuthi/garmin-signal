"""Warm the local model when Signal starts, so the first Ask question doesn't pay for loading it.

Runs in a background thread and never blocks startup or raises: if Ollama is off or the model is
missing, the first question reports that as usual. Set OLLAMA_WARMUP=0 to skip it.
"""
from __future__ import annotations

import os
import threading

from ..agent.tools import TOOLS
from ..observability import logger
from .base import prompt
from .factory import get_provider
from .ollama_provider import OllamaProvider


def warm_up() -> None:
    try:
        provider = get_provider()
        if not isinstance(provider, OllamaProvider):
            return
        timing = provider.warm_up(prompt("ask_system.md"), list(TOOLS.values()))
        logger.info("local model warmed up", extra={"model": provider.model, **timing})
    except Exception as exc:  # a warm-up must never break startup
        logger.info("local model warm-up skipped", extra={"error_type": type(exc).__name__})


def warm_up_in_background() -> threading.Thread | None:
    if os.getenv("OLLAMA_WARMUP", "1").strip().lower() in ("0", "false", "no", "off"):
        return None
    thread = threading.Thread(target=warm_up, name="ollama-warmup", daemon=True)
    thread.start()
    return thread
