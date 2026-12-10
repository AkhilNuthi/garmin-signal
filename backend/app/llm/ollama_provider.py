"""Local models through Ollama's chat API (the default: nothing leaves this computer)."""
from __future__ import annotations

import json
import os
import re
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

import requests

from ..agent.tools import Tool
from .base import ProviderUnavailable, ToolCall, ToolResult, Turn
from .untrusted import fence


def _get_it(model: str) -> str:
    from ..settings_store import get_model_hint  # late: settings_store is app-level
    return get_model_hint(model)

TIMEOUT_S = 180
# Room for the ~5k-token tools prompt plus a few rounds of results. Smaller means less GPU memory, so an 8B model
# fits entirely on an 8 GB card; raise it with OLLAMA_NUM_CTX if answers get cut off.
NUM_CTX = 12288
# Ask answers are at most ~200 words; this stops a runaway answer (e.g. a data dump) after ~30 s instead of minutes.
NUM_PREDICT = 800
# Stay loaded between questions (Ollama's default is 5 minutes). Longer keeps answers quick but holds ~6 GB of GPU memory
# for qwen3:8b while idle; after 10 idle minutes the next question first reloads the model (a few seconds).
KEEP_ALIVE = os.getenv("OLLAMA_KEEP_ALIVE", "10m")
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
# "qwen3:14b", "llama3.1:8b-instruct-q4_K_M", "gemma3:270m", and Ollama's /api/show parameter_size ("268.10M", "8.2B")
_SIZE = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)([bm])(?![a-z])", re.IGNORECASE)
_SHOWN: dict[tuple[str, str], dict[str, Any]] = {}  # /api/show replies by (url, model); a model's details don't change while pulled


@dataclass(frozen=True)
class Profile:
    """Recommended settings for a model size. OLLAMA_NUM_CTX, OLLAMA_NUM_PREDICT and OLLAMA_TIMEOUT_S override them."""
    name: str
    max_billions: float
    num_ctx: int
    num_predict: int
    timeout_s: int
    think: bool = False  # Ollama's thinking mode, for models that have it
    num_batch: int | None = None  # prompt batch size; smaller caps the compute buffers, which dominate a tiny model's memory


# num_ctx stays at 12k up to 20B: the prompt alone is ~6-9k tokens, and each extra 1k of context costs ~150 MB of fp16 KV cache
# on an 8B model (~170 MB on 14B), which is what pushes a model off an 8 or 12 GB GPU. Small models are mostly run on a
# CPU, where writing is slow, so they get a longer timeout. Models over 20B assume a 24 GB GPU.
# Thinking stays off where it can: hidden reasoning makes an answer several times slower, and the tools do the work. But
# with it off, qwen3:4b reasons anyway, as plain text in the answer, and never calls a tool (49% correct on held-out evals).
# With it on, that reasoning goes to Ollama's separate `thinking` field and the tool calls come through. Thinking tokens
# count towards num_predict, hence the larger cap. OLLAMA_THINK=0/1 overrides.
# Tiny models (under 1B) run the compact Ask engine: one short planning prompt (~1k tokens) and a JSON plan, never tool
# results, so 2k of context is plenty. That keeps weights + KV cache + compute buffers under ~500 MB, CPU or GPU.
PROFILES = (
    Profile("tiny", 1, 2048, 256, 60, num_batch=256),  # gemma3:270m, functiongemma, LFM2-350M, granite4:350m, qwen3:0.6b
    Profile("small", 5, NUM_CTX, 2000, 300, think=True),  # qwen3:4b and below: CPU-only machines, 16 GB RAM
    Profile("medium", 10, NUM_CTX, NUM_PREDICT, TIMEOUT_S),  # qwen3:8b, llama3.1:8b: an 8 GB GPU
    Profile("large", 20, NUM_CTX, 1000, 240),    # qwen3:14b: 12-16 GB of VRAM
    Profile("xl", float("inf"), 16384, 1000, 300),  # qwen3:30b/32b: 24 GB of VRAM
)
DEFAULT_PROFILE = next(p for p in PROFILES if p.name == "medium")


def _billions(text: str) -> float | None:
    match = _SIZE.search(text)
    if not match:
        return None
    return float(match.group(1)) / (1000 if match.group(2).lower() == "m" else 1)


def model_billions(model: str, parameter_size: str | None = None) -> float | None:
    """Parameter count in billions: from Ollama's ``parameter_size`` when known ("268.10M" -> 0.268), else from the
    model tag ("qwen3:14b" -> 14, "gemma3:270m" -> 0.27), else None. A custom tag like "signal-ask:0.1" says nothing."""
    if parameter_size and (size := _billions(parameter_size)) is not None:
        return size
    name, _, tag = model.partition(":")
    return _billions(tag) or _billions(name)


def profile_for(model: str, parameter_size: str | None = None) -> Profile:
    billions = model_billions(model, parameter_size)
    if billions is None:
        return DEFAULT_PROFILE
    return next(p for p in PROFILES if billions <= p.max_billions)


def show(url: str, model: str) -> dict[str, Any]:
    """Ollama's /api/show for ``model`` (capabilities, details), cached; empty when Ollama or the model isn't there."""
    key = (url.rstrip("/"), model)
    if key not in _SHOWN:
        try:
            response = requests.post(f"{key[0]}/api/show", json={"model": model}, timeout=10)
            data = response.json() if response.status_code == 200 else None
        except (requests.RequestException, ValueError):
            data = None
        if data is None:
            return {}  # not cached: the model may be pulled later
        _SHOWN[key] = data
    return _SHOWN[key]


def _env_int(name: str) -> int | None:
    value = os.getenv(name, "").strip()
    return int(value) if value.isdigit() and int(value) > 0 else None


def model_options(model: str, parameter_size: str | None = None) -> dict[str, Any]:
    """The profile for this model, with OLLAMA_NUM_CTX / OLLAMA_NUM_PREDICT / OLLAMA_TIMEOUT_S / OLLAMA_THINK /
    OLLAMA_NUM_BATCH taking precedence."""
    p = profile_for(model, parameter_size)
    think = os.getenv("OLLAMA_THINK", "").strip().lower()
    options = {"profile": p.name, "num_ctx": _env_int("OLLAMA_NUM_CTX") or p.num_ctx,
               "num_predict": _env_int("OLLAMA_NUM_PREDICT") or p.num_predict, "timeout_s": _env_int("OLLAMA_TIMEOUT_S") or p.timeout_s,
               "think": think in ("1", "true", "yes", "on") if think else p.think}
    if num_batch := _env_int("OLLAMA_NUM_BATCH") or p.num_batch:
        options["num_batch"] = num_batch
    return options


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
        body["options"] = {**body["options"], "num_predict": self.provider.options["num_predict"]}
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
        # A tag that names no size (a custom or fine-tuned model) is sized from /api/show instead of guessed as medium.
        size = None if model_billions(model) is not None else (show(self.url, model).get("details") or {}).get("parameter_size")
        self.options = model_options(model, size)

    @property
    def tiny(self) -> bool:
        """Under 1B parameters: Ask uses the compact engine."""
        return self.options["profile"] == "tiny"

    def capabilities(self) -> list[str]:
        """What the model supports (from /api/show, cached); empty when unknown."""
        if self._capabilities is None:
            self._capabilities = list(show(self.url, self.model).get("capabilities") or [])
        return self._capabilities

    def base_body(self, temperature: float) -> dict[str, Any]:
        body: dict[str, Any] = {"model": self.model, "stream": False, "keep_alive": KEEP_ALIVE,
                                "options": {"temperature": temperature, "num_ctx": self.options["num_ctx"]}}
        if self.options.get("num_batch"):
            body["options"]["num_batch"] = self.options["num_batch"]
        if "thinking" in self.capabilities():
            body["think"] = self.options["think"]  # see PROFILES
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
            response = requests.post(f"{self.url}{path}", json=body, timeout=self.options["timeout_s"], stream=stream)
        except requests.RequestException as exc:
            raise ProviderUnavailable(self._unreachable()) from exc
        if response.status_code == 404:
            raise ProviderUnavailable(f"The model {self.model} isn't downloaded. {_get_it(self.model)}.")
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

    def unload(self) -> bool:
        """Free the model's memory now (``keep_alive: 0``). Best-effort: False when Ollama couldn't be told, never raises."""
        return unload(self.url, self.model)

    def start(self, system: str, tools: list[Tool]) -> OllamaSession:
        return OllamaSession(self, system, tools)

    def complete(self, system: str, user: str) -> Turn:
        data = self.post("/api/chat", {**self.base_body(0.3), "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        message = data.get("message") or {}
        return Turn(text=_THINK.sub("", message.get("content") or "").strip(),
                    usage={"input_tokens": data.get("prompt_eval_count") or 0, "output_tokens": data.get("eval_count") or 0},
                    timing=ollama_timing(data))

    def plan(self, system: str, user: str, schema: dict[str, Any]) -> Turn:
        """One JSON reply that must match ``schema``: Ollama turns the schema into a grammar, so the model can't write
        anything else. Used by the compact Ask engine."""
        body = {**self.base_body(0), "format": schema,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        body.pop("think", None)
        if "thinking" in self.capabilities():
            body["think"] = False  # the grammar leaves no room for reasoning text
        body["options"] = {**body["options"], "num_predict": self.options["num_predict"]}
        data = self.post("/api/chat", body)
        message = data.get("message") or {}
        return Turn(text=_THINK.sub("", message.get("content") or "").strip(),
                    usage={"input_tokens": data.get("prompt_eval_count") or 0, "output_tokens": data.get("eval_count") or 0},
                    timing=ollama_timing(data))

    def status(self) -> dict[str, Any]:
        """Whether Ask can use this model, with the exact command to fix it if not, and how much of it is on the GPU."""
        settings = {"num_ctx": self.options["num_ctx"], "num_predict": self.options["num_predict"], "profile": self.options["profile"],
                    "keep_alive": KEEP_ALIVE}
        try:
            response = requests.get(f"{self.url}/api/tags", timeout=3)
            response.raise_for_status()
            models = response.json().get("models", [])
        except (requests.RequestException, ValueError):
            return {"reachable": False, "error": self._unreachable(), **settings}
        names = {m.get("name") for m in models} | {m.get("model") for m in models}
        if not names & {self.model, f"{self.model}:latest"}:
            pulled = sorted(n for n in names if n)
            hint = _get_it(self.model)
            if hint.startswith("Run"):
                hint += f" (or `docker compose exec ollama ollama pull {self.model}` for the bundled Ollama)"
            return {"reachable": True, "error": f"The model {self.model} isn't downloaded yet. {hint}."
                    + (f" Downloaded: {', '.join(pulled[:8])}." if pulled else ""), "models": pulled, **settings}
        return {"reachable": True, "error": None, **settings, **self.gpu()}

    def _unreachable(self) -> str:
        where = f"Ollama isn't running at {self.url}."
        if "host.docker.internal" in self.url:
            return (f"{where} Install it from https://ollama.com/download and start it on this computer (or run "
                    f"`docker compose --profile local-ai up -d` with OLLAMA_URL=http://ollama:11434), then `ollama pull {self.model}`.")
        return (f"{where} Start the Ollama app or run `ollama serve`. Not installed? Get it from https://ollama.com/download, "
                f"then run `ollama pull {self.model}`.")

    def gpu(self) -> dict[str, Any]:
        """How much of the loaded model sits in GPU memory, from Ollama's /api/ps. Empty when it isn't loaded or unknown.

        Below 100%, part of the model runs on the CPU, which makes answers several times slower."""
        try:
            response = requests.get(f"{self.url}/api/ps", timeout=3)
            loaded = response.json().get("models", []) if response.status_code == 200 else []
        except (requests.RequestException, ValueError):
            return {}
        entry = next((m for m in loaded if self.model in (m.get("name"), m.get("model"))
                      or f"{self.model}:latest" in (m.get("name"), m.get("model"))), None)
        if not entry or not entry.get("size"):
            return {"loaded": False}
        size, vram = int(entry["size"]), int(entry.get("size_vram") or 0)
        percent = round(100 * vram / size)
        out: dict[str, Any] = {"loaded": True, "gpu_percent": percent, "size_bytes": size, "vram_bytes": vram}
        if entry.get("context_length"):
            out["context_length"] = entry["context_length"]
        if percent < 100:
            out["gpu_hint"] = (f"{100 - percent}% of {self.model} runs on the CPU, which slows answers down. Set OLLAMA_FLASH_ATTENTION=1 and "
                               "OLLAMA_KV_CACHE_TYPE=q8_0 where Ollama runs and restart it, lower OLLAMA_NUM_CTX, or choose a smaller model.")
        return out


def unload(url: str, model: str) -> bool:
    """Ask Ollama at ``url`` to drop ``model`` from memory. The next request loads it again."""
    try:
        response = requests.post(f"{url.rstrip('/')}/api/generate", json={"model": model, "keep_alive": 0}, timeout=15)
    except requests.RequestException:
        return False
    return response.status_code < 400
