"""What an eval run measured: provider, model and prompt version, so results can be compared like for like."""
from __future__ import annotations

import hashlib
import importlib
from pathlib import Path

PROMPTS = Path(__file__).resolve().parent.parent / "app" / "llm" / "prompts"


def prompt_version() -> str:
    """The app's own prompt version when it defines one, else a short hash of the prompt files."""
    for module_name in ("app.llm.base", "app.llm.agent", "app.llm.prompts"):
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            continue
        for attr in ("PROMPT_VERSION", "prompt_version"):
            value = getattr(module, attr, None)
            if callable(value):
                try:
                    value = value()
                except TypeError:
                    continue
            if isinstance(value, str) and value:
                return value
    digest = hashlib.sha256()
    for path in sorted(PROMPTS.glob("*.md")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()[:12]


def run_info(provider: str, model: str) -> dict[str, str]:
    return {"provider": provider, "model": model, "prompt_version": prompt_version()}
