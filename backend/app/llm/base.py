"""The provider interface every language model sits behind.

A ``Session`` keeps the provider's own message list, so nothing a provider needs (for example
Claude's thinking blocks, which must be sent back unchanged) is lost by translating to a common format.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

from ..agent.tools import Tool

PROMPTS = Path(__file__).resolve().parent / "prompts"

Stop = Literal["done", "tool_use", "refused", "max_tokens"]


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]


@dataclass
class Turn:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    stop: Stop = "done"
    usage: dict[str, int] = field(default_factory=dict)
    timing: dict[str, float] = field(default_factory=dict)  # provider-reported ms, e.g. Ollama load/prompt/generate


@dataclass
class ToolResult:
    call: ToolCall
    content: dict[str, Any]
    is_error: bool = False


class ProviderUnavailable(RuntimeError):
    """The model can't be reached or isn't set up. The message tells the person what to do."""


class Session(Protocol):
    def send_user(self, text: str) -> Turn: ...
    def send_tool_results(self, results: list[ToolResult]) -> Turn: ...


class Provider(Protocol):
    name: str
    model: str
    privacy: str  # "local" or "sent_to_anthropic"

    def start(self, system: str, tools: list[Tool]) -> Session: ...
    def complete(self, system: str, user: str) -> Turn: ...
    def status(self) -> dict[str, Any]: ...


def prompt(name: str) -> str:
    return (PROMPTS / name).read_text(encoding="utf-8").strip()


def add_usage(total: dict[str, int], usage: dict[str, int]) -> dict[str, int]:
    for key, value in usage.items():
        total[key] = total.get(key, 0) + (value or 0)
    return total
