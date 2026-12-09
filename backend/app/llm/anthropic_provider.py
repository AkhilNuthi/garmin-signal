"""Claude through the Anthropic API (opt-in: questions and the numbers that answer them leave this computer)."""
from __future__ import annotations

from typing import Any

import anthropic

from ..agent.tools import Tool
from .base import ProviderUnavailable, ToolCall, ToolResult, Turn
from .untrusted import fence

MAX_TOKENS = 16000
EFFORT = "medium"
FALLBACK_BETA = "server-side-fallback-2026-07-01"  # on a policy refusal the API retries on a substitute model
STOPS = {"tool_use": "tool_use", "end_turn": "done", "stop_sequence": "done", "refusal": "refused", "max_tokens": "max_tokens"}


def _usage(response: Any) -> dict[str, int]:
    usage = getattr(response, "usage", None)
    return {key: getattr(usage, key, 0) or 0 for key in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")}


def _turn(response: Any) -> Turn:
    text = "".join(b.text for b in response.content if getattr(b, "type", None) == "text").strip()
    calls = [ToolCall(id=b.id, name=b.name, args=dict(b.input or {})) for b in response.content if getattr(b, "type", None) == "tool_use"]
    stop = STOPS.get(response.stop_reason or "", "done")
    if stop == "done" and calls:
        stop = "tool_use"
    return Turn(text=text, tool_calls=calls, stop=stop, usage=_usage(response))


class AnthropicSession:
    def __init__(self, provider: AnthropicProvider, system: str, tools: list[Tool]):
        self.provider = provider
        # The system prompt and tool list never change within a session, so they form a cacheable prefix.
        self.system = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
        self.tools = [{"name": t.name, "description": t.description, "input_schema": t.input_schema()} for t in tools]
        self.messages: list[dict[str, Any]] = []

    def _create(self) -> Turn:
        response = self.provider.create(system=self.system, tools=self.tools, messages=self.messages)
        self.messages.append({"role": "assistant", "content": response.content})  # unchanged: thinking blocks must go back as-is
        return _turn(response)

    def send_user(self, text: str) -> Turn:
        self.messages.append({"role": "user", "content": text})
        return self._create()

    def send_tool_results(self, results: list[ToolResult]) -> Turn:
        self.messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": r.call.id, "content": fence(r.call.name, r.content), "is_error": r.is_error} for r in results
        ]})
        return self._create()


class AnthropicProvider:
    name = "anthropic"
    privacy = "sent_to_anthropic"

    def __init__(self, model: str, api_key: str, client: Any = None):
        if not api_key and client is None:
            raise ProviderUnavailable("Add a Claude API key in Settings → AI assistants, or switch to the local model.")
        self.model = model
        self.client = client or anthropic.Anthropic(api_key=api_key, max_retries=2, timeout=120)

    def create(self, **kwargs: Any) -> Any:
        try:
            return self.client.beta.messages.create(
                model=self.model, max_tokens=MAX_TOKENS, output_config={"effort": EFFORT},
                betas=[FALLBACK_BETA], fallbacks="default", **kwargs,
            )
        except anthropic.AuthenticationError as exc:
            raise ProviderUnavailable("Claude rejected the API key. Check it in Settings → AI assistants.") from exc
        except anthropic.PermissionDeniedError as exc:
            raise ProviderUnavailable("This API key can't use that Claude model.") from exc
        except anthropic.NotFoundError as exc:
            raise ProviderUnavailable(f"Unknown Claude model: {self.model}.") from exc
        except anthropic.RateLimitError as exc:
            raise ProviderUnavailable("Claude is rate-limiting this key. Try again in a minute.") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderUnavailable(f"Claude returned an error ({exc.status_code}). Try again shortly.") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderUnavailable("Can't reach the Claude API. Check the internet connection.") from exc

    def start(self, system: str, tools: list[Tool]) -> AnthropicSession:
        return AnthropicSession(self, system, tools)

    def complete(self, system: str, user: str) -> Turn:
        return _turn(self.create(system=system, messages=[{"role": "user", "content": user}]))

    def status(self) -> dict[str, Any]:
        return {"reachable": True, "error": None}  # checked when the key is saved; avoid a paid call on every page load


def verify_key(api_key: str) -> None:
    """Cheap check that a key works (lists models; no tokens billed)."""
    try:
        anthropic.Anthropic(api_key=api_key, max_retries=1, timeout=15).models.list(limit=1)
    except anthropic.AuthenticationError as exc:
        raise ProviderUnavailable("Claude rejected that API key.") from exc
    except anthropic.APIConnectionError as exc:
        raise ProviderUnavailable("Can't reach the Claude API to check the key.") from exc
    except anthropic.APIStatusError as exc:
        raise ProviderUnavailable(f"Claude returned an error ({exc.status_code}) while checking the key.") from exc
