"""Local models through Ollama's chat API (the default: nothing leaves this computer)."""
from __future__ import annotations

import json
import os
import re
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import requests

from ..agent.tools import Tool
from .base import ProviderUnavailable, ToolCall, ToolResult, Turn
from .untrusted import fence

TIMEOUT_S = 180
# Room for the ~5k-token tools prompt plus a few rounds of results. Smaller means less GPU memory, so an 8B model
# fits entirely on an 8 GB card; raise it with OLLAMA_NUM_CTX if answers get cut off.
NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "12288"))
# Ask answers are at most ~200 words; this stops a runaway answer (e.g. a data dump) after ~30 s instead of minutes.
NUM_PREDICT = int(os.getenv("OLLAMA_NUM_PREDICT", "800"))
KEEP_ALIVE = os.getenv("OLLAMA_KEEP_ALIVE", "30m")  # stay loaded between questions (Ollama's default is 5 minutes)
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


def _tool_spec(tool: Tool) -> dict[str, Any]:
    return {"type": "function", "function": {"name": tool.name, "description": tool.description, "parameters": tool.input_schema()}}


def ollama_timing(data: dict[str, Any]) -> dict[str, float]:
    """Ollama reports nanoseconds: model load, prompt processing and token generation."""
    keys = {"load_ms": "load_duration", "prompt_ms": "prompt_eval_duration", "generate_ms": "eval_duration", "server_ms": "total_duration"}
    return {name: round(data[key] / 1e6, 1) for name, key in keys.items() if isinstance(data.get(key), (int, float))}


class OllamaSession:
    def __init__(self, provider: OllamaProvider, system: str, tools: list[Tool]):
        self.provider = provider
        self.tools = [_tool_spec(t) for t in tools]
        self.messages: list[dict[str, Any]] = [{"role": "system", "content": system}]
        self.on_text: Callable[[str], None] | None = None  # set by the agent to receive answer text as it is written

    def _chat(self) -> Turn:
        body = {**self.provider.base_body(0), "messages": self.messages, "tools": self.tools}
        body["options"] = {**body["options"], "num_predict": NUM_PREDICT}
        data = self._stream(body) if self.on_text else self.provider.post("/api/chat", body)
        message = data.get("message") or {}
        self.messages.append({k: v for k, v in message.items() if k in ("role", "content", "tool_calls")})
        calls = []
        for raw in message.get("tool_calls") or []:
            fn = raw.get("function") or {}
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            calls.append(ToolCall(id=raw.get("id") or uuid.uuid4().hex[:12], name=fn.get("name", ""), args=args))
        text = _THINK.sub("", message.get("content") or "").strip()
        usage = {"input_tokens": data.get("prompt_eval_count") or 0, "output_tokens": data.get("eval_count") or 0}
        stop = "tool_use" if calls else ("max_tokens" if data.get("done_reason") == "length" else "done")
        return Turn(text=text, tool_calls=calls, stop=stop, usage=usage, timing=ollama_timing(data))

    def _stream(self, body: dict[str, Any]) -> dict[str, Any]:
        """Stream /api/chat, passing each piece of text to ``on_text``; return the same shape as a non-streamed reply."""
        content, calls, last = [], [], {}
        for chunk in self.provider.stream("/api/chat", {**body, "stream": True}):
            message = chunk.get("message") or {}
            if piece := message.get("content"):
                content.append(piece)
                self.on_text(piece)
            calls += message.get("tool_calls") or []
            last = chunk
        return {**last, "message": {"role": "assistant", "content": "".join(content), **({"tool_calls": calls} if calls else {})}}

    def send_user(self, text: str) -> Turn:
        self.messages.append({"role": "user", "content": text})
        return self._chat()

    def send_tool_results(self, results: list[ToolResult]) -> Turn:
        for r in results:
            self.messages.append({"role": "tool", "tool_name": r.call.name, "content": fence(r.call.name, r.content)})
        return self._chat()


class OllamaProvider:
    name = "ollama"
    privacy = "local"

    def __init__(self, model: str, url: str):
        self.model, self.url = model, url.rstrip("/")
        self._capabilities: list[str] | None = None

    def capabilities(self) -> list[str]:
        """What the model supports (from /api/show, cached); empty when unknown."""
        if self._capabilities is None:
            try:
                response = requests.post(f"{self.url}/api/show", json={"model": self.model}, timeout=10)
                self._capabilities = list(response.json().get("capabilities") or []) if response.status_code == 200 else []
            except (requests.RequestException, ValueError):
                self._capabilities = []
        return self._capabilities

    def base_body(self, temperature: float) -> dict[str, Any]:
        body: dict[str, Any] = {"model": self.model, "stream": False, "keep_alive": KEEP_ALIVE,
                                "options": {"temperature": temperature, "num_ctx": NUM_CTX}}
        if "thinking" in self.capabilities():
            body["think"] = False  # long hidden reasoning makes a local model several times slower; the tools do the work
        return body

    def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        return self._request(path, body, stream=False).json()

    def stream(self, path: str, body: dict[str, Any]) -> Iterator[dict[str, Any]]:
        """Ollama streams one JSON object per line; the last has ``done: true`` and the timings."""
        response = self._request(path, body, stream=True)
        with response:
            for line in response.iter_lines():
                if line:
                    yield json.loads(line)

    def _request(self, path: str, body: dict[str, Any], stream: bool) -> requests.Response:
        try:
            response = requests.post(f"{self.url}{path}", json=body, timeout=TIMEOUT_S, stream=stream)
        except requests.RequestException as exc:
            raise ProviderUnavailable(f"Ollama isn't reachable at {self.url}. Start it, then run `ollama pull {self.model}`.") from exc
        if response.status_code == 404:
            raise ProviderUnavailable(f"The model {self.model} isn't downloaded. Run `ollama pull {self.model}`.")
        if response.status_code >= 400 and "does not support tools" in response.text:
            raise ProviderUnavailable(f"The model {self.model} can't call tools, which Ask Signal needs. "
                                      "Choose one that can in Settings, for example qwen3:8b (`ollama pull qwen3:8b`).")
        if response.status_code >= 400:
            detail = response.text[:200]
            raise ProviderUnavailable(f"Ollama returned {response.status_code}: {detail}")
        return response

    def warm_up(self, system: str, tools: list[Tool]) -> dict[str, float]:
        """Load the model and process the Ask system prompt and tools once, generating a single token.

        Uses the same model, num_ctx and prompt prefix as a real question, so Ollama keeps the model loaded
        and can reuse the cached prefix instead of reloading (which takes 10+ seconds on a cold start)."""
        body = {**self.base_body(0), "tools": [_tool_spec(t) for t in tools],
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": "hi"}]}
        body["options"] = {**body["options"], "num_predict": 1}
        return ollama_timing(self.post("/api/chat", body))

    def start(self, system: str, tools: list[Tool]) -> OllamaSession:
        return OllamaSession(self, system, tools)

    def complete(self, system: str, user: str) -> Turn:
        data = self.post("/api/chat", {**self.base_body(0.3), "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        message = data.get("message") or {}
        return Turn(text=_THINK.sub("", message.get("content") or "").strip(),
                    usage={"input_tokens": data.get("prompt_eval_count") or 0, "output_tokens": data.get("eval_count") or 0},
                    timing=ollama_timing(data))

    def status(self) -> dict[str, Any]:
        try:
            response = requests.get(f"{self.url}/api/tags", timeout=3)
            response.raise_for_status()
            names = {m.get("name") for m in response.json().get("models", [])} | {m.get("model") for m in response.json().get("models", [])}
        except (requests.RequestException, ValueError):
            return {"reachable": False, "error": f"Ollama isn't reachable at {self.url}."}
        wanted = {self.model, f"{self.model}:latest"}
        if not names & wanted:
            return {"reachable": True, "error": f"Model not downloaded yet: run `ollama pull {self.model}`."}
        return {"reachable": True, "error": None}
