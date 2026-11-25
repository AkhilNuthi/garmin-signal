"""Ask Signal: answer a question about the person's data with tool calls, then check every number.

The loop runs at most ``MAX_ROUNDS`` rounds of tool calls. After the answer, ``grounding.check``
compares its numbers with what the tools returned; if any number isn't backed, the model gets one
chance to correct or remove it, and the result says whether the final answer is fully verified.
"""
from __future__ import annotations

import time
from datetime import date, timedelta
from typing import Any

from pydantic import ValidationError

from .. import clock
from ..agent.tools import TOOLS, run_tool
from ..observability import logger
from . import grounding
from .base import Provider, ToolResult, Turn, add_usage, prompt

MAX_ROUNDS = 8
REPAIR_ROUNDS = 2
REFUSED = "I can't help with that one. Try asking about your sleep, recovery, training or journal."
GAVE_UP = "I couldn't finish working that out. Try a narrower question, for example one metric over one week."


def calendar(today: date) -> str:
    """Exact date ranges for common phrases, so the model never has to work out weeks itself."""
    monday = today - timedelta(days=today.weekday())
    first = today.replace(day=1)
    last_month_end = first - timedelta(days=1)
    rows = [
        ("this week", monday, today),
        ("last week", monday - timedelta(days=7), monday - timedelta(days=1)),
        ("the week before last week", monday - timedelta(days=14), monday - timedelta(days=8)),
        ("yesterday", today - timedelta(days=1), today - timedelta(days=1)),
        *((f"last {n} days", today - timedelta(days=n - 1), today) for n in (3, 4, 5, 7, 10, 14, 28, 30, 60, 90)),
        ("last 2 weeks", today - timedelta(days=13), today),
        ("last 4 weeks", today - timedelta(days=27), today),
        (f"this month ({first:%B})", first, today),
        (f"last month ({last_month_end:%B})", last_month_end.replace(day=1), last_month_end),
    ]
    lines = [f"- {name}: {a.isoformat()} to {b.isoformat()}" for name, a, b in rows]
    lines += [f"- {'last ' if i else 'today, '}{d:%A}: {d.isoformat()}" for i, d in ((i, today - timedelta(days=i)) for i in range(7))]
    lines.append(f"- last night: overnight values (sleep, HRV) are stored under the morning's date, so last night is {today.isoformat()}")
    return "\n".join(lines)


def _question_message(question: str, mode: str, today: date, history: list[dict[str, str]]) -> str:
    who = "the demo athlete (synthetic data)" if mode == "demo" else "the person's own synced data"
    lines = [f"Today is {today:%A} {today.isoformat()}. The data is {who}.",
             "Use these exact date ranges when the question uses these phrases (weeks run Monday to Sunday):", calendar(today)]
    if history:
        lines.append("Earlier in this conversation:")
        lines += [f"{'Q' if h['role'] == 'user' else 'A'}: {h['text']}" for h in history[-6:]]
    lines.append(f"Question: {question}")
    return "\n".join(lines)


def _run_calls(turn: Turn, mode: str, sources: list[dict[str, Any]], evidence: list[Any]) -> list[ToolResult]:
    results = []
    for call in turn.tool_calls:
        try:
            content = run_tool(call.name, call.args, mode)
            ok = True
        except KeyError:
            content, ok = {"error": f"Unknown tool {call.name}. Available: {', '.join(TOOLS)}."}, False
        except ValidationError as exc:
            content, ok = {"error": "Invalid arguments: " + "; ".join(e["msg"] for e in exc.errors()[:3])}, False
        except Exception as exc:  # a tool bug must not take the request down
            logger.warning("tool failed", extra={"tool": call.name, "error_type": type(exc).__name__})
            content, ok = {"error": "The tool failed; try different arguments."}, False
        sources.append({"tool": call.name, "args": call.args, "ok": ok})
        if ok:
            evidence.append(content)
            evidence.append(call.args)
        results.append(ToolResult(call, content, is_error=not ok))
    return results


def _drive(session: Any, turn: Turn, mode: str, sources: list, evidence: list, usage: dict, rounds: int) -> tuple[Turn, int]:
    while turn.stop == "tool_use" and rounds > 0:
        turn = session.send_tool_results(_run_calls(turn, mode, sources, evidence))
        add_usage(usage, turn.usage)
        rounds -= 1
    return turn, rounds


def ask(question: str, mode: str, provider: Provider, history: list[dict[str, str]] | None = None) -> dict[str, Any]:
    started = time.perf_counter()
    today = clock.today()
    session = provider.start(prompt("ask_system.md"), list(TOOLS.values()))
    sources: list[dict[str, Any]] = []
    evidence: list[Any] = [question]
    usage: dict[str, int] = {}

    turn = session.send_user(_question_message(question, mode, today, history or []))
    add_usage(usage, turn.usage)
    turn, left = _drive(session, turn, mode, sources, evidence, usage, MAX_ROUNDS)
    rounds = MAX_ROUNDS - left

    if turn.stop == "refused":
        answer, check = REFUSED, {"checked": 0, "unsupported": [], "verified": True}
    else:
        answer = turn.text or GAVE_UP
        check = grounding.check(answer, evidence)
        if not check["verified"] and turn.stop == "done":
            repair = session.send_user(
                "These numbers in your answer are not in any tool result: " + ", ".join(check["unsupported"])
                + ". Call a tool to get the right values, or remove them. Reply with the corrected answer only."
            )
            add_usage(usage, repair.usage)
            repair, _ = _drive(session, repair, mode, sources, evidence, usage, REPAIR_ROUNDS)
            if repair.text and repair.stop == "done":
                answer = repair.text
                check = grounding.check(answer, evidence)
            check["repaired"] = True

    return {
        "answer": answer,
        "sources": sources,
        "grounding": check,
        "provider": provider.name,
        "model": provider.model,
        "privacy": provider.privacy,
        "rounds": rounds,
        "usage": usage,
        "latency_ms": round((time.perf_counter() - started) * 1000),
    }
