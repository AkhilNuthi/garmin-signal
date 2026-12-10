"""Ask Signal's compact engine, for tiny local models (under 1B parameters, under ~500 MB loaded).

The model does one job: turn the question into a JSON lookup plan (``plan.py``), under a grammar so the plan is always
well formed. Code then runs the lookups and writes the answer (``render.py``), so every number is copied from the data
and tool results never go back into a model. That keeps the prompt near 1k tokens and the context at 2k, which is what
lets the whole model fit in about 500 MB, and it removes most of the room for prompt injection.

Same signature and result shape as ``agent.ask``; ``engine.ask`` picks between the two.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from functools import lru_cache
from typing import Any

from pydantic import ValidationError

from .. import clock
from ..agent.tools import run_tool
from ..observability import logger
from . import followups, plan, render, router, untrusted
from .agent import Emit, _check, _clip, _finish, _lookups, _small_talk, answer_kind, clean_hint, summarize_timeline
from .base import Turn, add_usage, prompt

SYSTEM = "compact_system.md"  # off-the-shelf tiny models: tools, metrics, windows and examples (~1.4k tokens)
TUNED = "compact_tuned.md"     # Signal's fine-tuned planner already knows all that (~60 tokens)
REPAIRS = 1  # one more plan when the first can't be used
GENERAL = {"untracked": render.UNTRACKED, "medical": render.MEDICAL, "other": render.OTHER}


@lru_cache(maxsize=4)
def _version(system: str) -> str:
    blob = json.dumps({"system": system, "schema": plan.schema()}, sort_keys=True)
    return "c-" + hashlib.sha256(blob.encode("utf-8")).hexdigest()[:10]


def system_for(model: str) -> str:
    """The prompt file for ``model``: the short one for Signal's fine-tuned planner (signal-ask*), else the full one.
    ASK_COMPACT_PROMPT=full|tuned overrides."""
    choice = os.getenv("ASK_COMPACT_PROMPT", "").strip().lower()
    if choice in ("full", "tuned"):
        return TUNED if choice == "tuned" else SYSTEM
    return TUNED if "signal-ask" in (model or "").lower() else SYSTEM


def prompt_version(model: str = "") -> str:
    return _version(prompt(system_for(model)))


def question_message(question: str, history: list[dict[str, Any]] | None = None, hint: str | None = None) -> str:
    today = clock.today()
    lines = [f"Today is {today:%A} {today.isoformat()}."]
    earlier = [h for h in history or [] if h.get("role") == "user"]
    answers = [h for h in history or [] if h.get("role") == "assistant" and h.get("sources")]
    if earlier:  # follow-ups like "and the week before?" reuse the last lookup with new dates
        lines.append(f"Previous question: {_clip(earlier[-1]['text'], 200)}")
        if answers:
            lines.append(f"Previous lookups: {_lookups(answers[-1]['sources'])}")
    if hint:
        lines.append(f'The previous plan was wrong; the user said: "{hint}"')
    lines.append(f"Q: {question}")
    return "\n".join(lines)


def _plan(provider: Any, system: str, message: str, question: str, timeline: list[dict[str, Any]],
          usage: dict[str, int]) -> tuple[plan.Plan, str]:
    started = time.perf_counter()
    turn: Turn = provider.plan(system, message, plan.schema())
    add_usage(usage, turn.usage)
    timeline.append({"step": "model", "kind": "plan", "ms": round((time.perf_counter() - started) * 1000, 1),
                     "input_tokens": turn.usage.get("input_tokens", 0), "output_tokens": turn.usage.get("output_tokens", 0), **turn.timing})
    try:
        return plan.calls_for(plan.parse(turn.text), question), turn.text
    except (ValueError, json.JSONDecodeError) as exc:
        return plan.Plan("data", [], [f"unreadable plan: {exc}"]), turn.text


def _run(call: plan.Call, mode: str, sources: list[dict[str, Any]], evidence: list[Any], timeline: list[dict[str, Any]],
         emit: Emit | None) -> dict[str, Any] | None:
    if emit:
        emit({"type": "tool", "tool": call.tool, "args": call.args})
    started = time.perf_counter()
    try:
        content, ok = run_tool(call.tool, call.args, mode), True
    except (KeyError, ValidationError, ValueError) as exc:
        content, ok = {"error": f"Invalid lookup: {type(exc).__name__}"}, False
    except Exception as exc:  # a tool bug must not take the request down
        logger.warning("tool failed", extra={"tool": call.tool, "error_type": type(exc).__name__})
        content, ok = {"error": "The lookup failed."}, False
    content, removed = untrusted.neutralise(content)  # same defence as the agent, though no model reads this
    timeline.append({"step": "tool", "tool": call.tool, "ok": ok, "ms": round((time.perf_counter() - started) * 1000, 1),
                     **({"neutralised": removed} if removed else {})})
    sources.append({"tool": call.tool, "args": call.args, "ok": ok})
    if not ok:
        return None
    evidence.append(untrusted.measured(content))
    evidence.append(call.args)
    return content


def ask(question: str, mode: str, provider: Any, history: list[dict[str, Any]] | None = None,
        on_event: Emit | None = None, hint: str | None = None, retry_of: str | None = None) -> dict[str, Any]:
    started = time.perf_counter()
    timeline: list[dict[str, Any]] = []
    route = router.route(question, history)
    timeline.append({"step": "route", "kind": route.kind, "topics": route.topics, "ms": round((time.perf_counter() - started) * 1000, 2)})
    if route.kind == "small_talk":
        return _small_talk(question, mode, provider, route.reply or "", timeline, started, on_event)

    system = prompt(system_for(provider.model))
    usage: dict[str, int] = {}
    message = question_message(question, history, clean_hint(hint))
    planned, raw = _plan(provider, system, message, question, timeline, usage)
    rounds = 1
    if not planned.calls and planned.kind in ("data", "science") and REPAIRS:
        problem = "; ".join(planned.errors) or "no lookups were planned for a data question"
        retry = f"{message}\nYour last plan could not be used ({_clip(problem, 200)}). Reply with a corrected plan."
        planned, raw = _plan(provider, system, retry, question, timeline, usage)
        rounds += 1
    if planned.kind == "science" and not planned.calls:
        planned.calls = [plan.Call("lookup_science", {"query": question[:200]}, {"query": question[:200]})]
    for call in planned.calls:  # the user's own words search the library better than a small model's paraphrase
        if call.tool == "lookup_science" and len(planned.calls) == 1:
            call.args["query"] = question[:200]

    sources: list[dict[str, Any]] = []
    evidence: list[Any] = [question]
    ans = render.Answer()
    if planned.kind in GENERAL:
        ans.add(GENERAL[planned.kind])
    if planned.kind in ("data", "science", "medical"):
        for call in planned.calls:
            content = _run(call, mode, sources, evidence, timeline, on_event)
            if content is not None:
                render.render(call, content, ans)
    if not ans.lines:
        ans.add(render.NOT_UNDERSTOOD)
    answer = ans.text
    evidence.append(ans.derived)
    check = _check(answer, evidence, timeline)
    if on_event:
        on_event({"type": "text", "delta": answer})

    kind = answer_kind(sources)
    if kind == "general":
        check["general"] = True
    earlier = [h["text"] for h in history or [] if h.get("role") == "user"]
    elapsed_ms = (time.perf_counter() - started) * 1000
    timings = summarize_timeline(timeline, round(elapsed_ms, 1))
    return _finish(mode, question, {
        "answer": answer, "kind": kind, "sources": sources, "grounding": check,
        "follow_ups": followups.suggest(question, route.topics, sources, kind, earlier),
        "provider": provider.name, "model": provider.model, "prompt_version": prompt_version(provider.model), "privacy": provider.privacy,
        "rounds": rounds, "usage": usage, "latency_ms": round(elapsed_ms), "timings": timings, "route": "compact", "memory_hits": [],
        "plan": {"kind": planned.kind, "errors": planned.errors},
    }, {"rounds": rounds, "route": {"engine": "compact", "topics": route.topics}, "plan": _clip(raw, 600), "plan_errors": planned.errors,
        "repaired": rounds > 1, "summary": timings, "timeline": timeline},
        followup=bool(history) and len(question.split()) <= 6, retry_of=retry_of)
