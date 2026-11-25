"""Pick the configured provider: local Ollama by default, Claude when the person opts in, or none."""
from __future__ import annotations

from .. import settings_store
from .anthropic_provider import AnthropicProvider
from .base import Provider
from .ollama_provider import OllamaProvider


def get_provider() -> Provider | None:
    """The configured provider, or None when AI features are switched off. May raise ProviderUnavailable."""
    name = settings_store.llm_provider()
    if name == "off":
        return None
    if name == "anthropic":
        return AnthropicProvider(settings_store.llm_model("anthropic"), settings_store.anthropic_api_key())
    return OllamaProvider(settings_store.llm_model("ollama"), settings_store.ollama_url())
