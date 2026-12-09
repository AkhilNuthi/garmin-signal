"""Ask Signal: answer a question about the person's data with tool calls, then check every number.

The loop runs at most ``MAX_ROUNDS`` rounds of tool calls. After the answer, ``grounding.check``
compares its numbers with what the tools returned; if any number isn't backed, the model gets one
chance to correct or remove it, and the result says whether the final answer is fully verified.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .. import clock, config, settings_store
from ..agent.tools import TOOLS, compact, run_tool
from ..observability import LOG_FILE, logger
from . import feedback, followups, grounding, memory, router, untrusted
from .base import Provider, ToolResult, Turn, add_usage, prompt

TIMINGS_FILE = Path(os.getenv("ASK_TIMINGS_FILE", str(LOG_FILE.parent / "ask_timings.jsonl")))
Emit = Callable[[dict[str, Any]], None]
MAX_ROUNDS = 8
REPAIR_ROUNDS = 2
# A tool result bigger than this is trimmed further before the model sees it. Ollama silently drops the start of a
# conversation that outgrows num_ctx (the system prompt and the question go first), and the model then answers a
# question nobody asked. ~8k characters is ~2.5k tokens, which leaves room for the ~9k-token prompt in a 12k context.
MAX_RESULT_CHARS = 8000
REFUSED = "I can't help with that one. Try asking about your sleep, recovery, training or journal."
GAVE_UP = "I couldn't finish working that out. Try a narrower question, for example one metric over one week."
# Tools that don't read the person's data: an answer using only these is general knowledge.
NOT_DATA = frozenset({"lookup_science", "convert"})
NUDGE = ("This question is about the person's own data, but you answered without looking anything up, and these numbers are "
         "not from their data: {numbers}. Call the tools now and answer from the results. If the question really doesn't need "
         "their data, repeat your previous answer unchanged.")
# Earlier turns sent with a question: enough for follow-ups ("and the week before?") without crowding out the tools.
HISTORY_ITEMS = 8
HISTORY_CHARS = 600
HINT_CHARS = 300


def prompt_version(system: str | None = None) -> str:
    """A short hash of the system prompt and every tool's schema: changes whenever what the model is told changes.

    Logged with every answer, feedback entry and eval run, so a score can be tied to the exact prompt behind it."""
    return _prompt_version(system or prompt("ask_system.md"), tuple(TOOLS))


@lru_cache(maxsize=8)
def _prompt_version(system: str, tool_names: tuple[str, ...]) -> str:
    tools = [{"name": t.name, "description": t.description, "schema": t.input_schema()} for t in (TOOLS[n] for n in tool_names)]
    blob = json.dumps({"system": system, "tools": tools}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


def calendar(today: date) -> str:
    """Exact date ranges for common phrases, with the tools' window name for each, so the model never works out dates."""
    monday = today - timedelta(days=today.weekday())
    first = today.replace(day=1)
    last_month_end = first - timedelta(days=1)
    rows = [
        ("this week", monday, today, "this_week"),
        ("last week", monday - timedelta(days=7), monday - timedelta(days=1), "last_week"),
        ("the week before last week", monday - timedelta(days=14), monday - timedelta(days=8), "week_before_last"),
        ("yesterday", today - timedelta(days=1), today - timedelta(days=1), "yesterday"),
        *((f"last {n} days", today - timedelta(days=n - 1), today, f"last_{n}_days") for n in (3, 4, 5, 7, 10, 14, 28, 30, 60, 90)),
        ("last 2 weeks", today - timedelta(days=13), today, "last_14_days"),
        ("last 4 weeks", today - timedelta(days=27), today, "last_28_days"),
        (f"this month ({first:%B})", first, today, "this_month"),
        (f"last month ({last_month_end:%B})", last_month_end.replace(day=1), last_month_end, "last_month"),
    ]
    month_end = last_month_end
    for _ in range(5):  # the five calendar months before last month, by name
        month_end = month_end.replace(day=1) - timedelta(days=1)
        rows.append((f"{month_end:%B %Y}", month_end.replace(day=1), month_end, f"{month_end:%Y-%m}"))
    lines = [f"- {name}: {a.isoformat()} to {b.isoformat()} (window={w})" for name, a, b, w in rows]
    lines += [f"- {'last ' if i else 'today, '}{d:%A}: {d.isoformat()} (window={d.isoformat()})" for i, d in ((i, today - timedelta(days=i)) for i in range(7))]
    lines.append(f"- last night: overnight values (sleep, HRV) are stored under the morning's date, so last night is {today.isoformat()}")
    return "\n".join(lines)


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " …"


def _lookups(sources: list[dict[str, Any]]) -> str:
    """``summarize_metric(metric=run_km, window=last_week)``: what an earlier answer looked up, so a follow-up can reuse it."""
    calls = []
    for source in sources[:6]:
        args = ", ".join(f"{k}={_clip(str(v), 40)}" for k, v in list((source.get("args") or {}).items())[:8])
        calls.append(f"{source.get('tool', '?')}({args})")
    return "; ".join(calls)


def _question_message(question: str, mode: str, today: date, history: list[dict[str, Any]],
                      examples: list[dict[str, Any]] | None = None, hint: str | None = None) -> str:
    who = "the demo athlete (synthetic data)" if mode == "demo" else "the person's own synced data"
    lines = [f"Today is {today:%A} {today.isoformat()}. The data is {who}.",
             "Date ranges for common phrases (weeks run Monday to Sunday). For tools that take a range, pass the window name "
             "shown in brackets instead of start/end:", calendar(today)]
    if history:
        lines.append("Earlier in this conversation (oldest first). Use it to understand follow-ups such as \"and the week "
                     "before?\" (same metric and lookup, different dates), but look up every number again:")
        for h in history[-HISTORY_ITEMS:]:
            if h["role"] == "user":
                lines.append(f"Q: {_clip(h['text'], HISTORY_CHARS)}")
            else:
                lines.append(f"A: {_clip(h['text'], HISTORY_CHARS)}")
                if h.get("sources"):
                    lines.append(f"   (looked up: {_lookups(h['sources'])})")
    if examples:
        lines.append(memory.prompt_block(examples))
    lines.append(f"Question: {question}")
    if hint:
        lines.append(f'The previous answer was wrong; the user said: "{hint}"')
    return "\n".join(lines)


def clean_hint(hint: str | None) -> str | None:
    """The person's note on a wrong answer, as one line of plain text; instruction-like text is removed like any free text."""
    text = " ".join((hint or "").replace('"', "'").split())[:HINT_CHARS]
    return untrusted.clean_text(text)[0] if text else None


def memory_on(plan: router.Route) -> bool:
    """Retrieval runs for data questions, when switched on; never for general ones ("how many steps is healthy?") or in a
    public demo. A data topic without "my" ("steps the week before last?") counts: the router's about_data is stricter."""
    data = plan.about_data or (any(t != "research" for t in plan.topics) and "research" not in plan.topics)
    return data and not config.demo_only() and settings_store.ask_memory_enabled()


class _Timed:
    """Wraps a provider session and records how long each model call takes, with the provider's own breakdown."""

    def __init__(self, session: Any, timeline: list[dict[str, Any]], emit: Emit | None = None):
        self.session, self.timeline, self.emit = session, timeline, emit
        self.streamed = False
        if emit and hasattr(session, "on_text"):  # providers that can stream send text as it is written
            session.on_text = self._text

    def _text(self, piece: str) -> None:
        self.streamed = True
        self.emit({"type": "text", "delta": piece})

    def _call(self, kind: str, fn: Any, arg: Any) -> Turn:
        started = time.perf_counter()
        self.streamed = False
        turn = fn(arg)
        if self.emit and self.streamed and turn.stop == "tool_use":  # text before a tool call isn't the answer
            self.emit({"type": "reset"})
        self.timeline.append({"step": "model", "kind": kind, "ms": round((time.perf_counter() - started) * 1000, 1),
                              "input_tokens": turn.usage.get("input_tokens", 0), "output_tokens": turn.usage.get("output_tokens", 0),
                              "tool_calls": len(turn.tool_calls), **turn.timing})
        return turn

    def send_user(self, text: str) -> Turn:
        return self._call("user", self.session.send_user, text)

    def send_tool_results(self, results: list[ToolResult]) -> Turn:
        return self._call("tool_results", self.session.send_tool_results, results)


def _run_calls(turn: Turn, mode: str, sources: list[dict[str, Any]], evidence: list[Any],
               timeline: list[dict[str, Any]] | None = None, emit: Emit | None = None) -> list[ToolResult]:
    results = []
    for call in turn.tool_calls:
        if emit:
            emit({"type": "tool", "tool": call.name, "args": call.args})
        started = time.perf_counter()
        try:
            content = _fit(run_tool(call.name, call.args, mode))
            ok = True
        except KeyError:
            content, ok = {"error": f"Unknown tool {call.name}. Available: {', '.join(TOOLS)}."}, False
        except ValidationError as exc:
            content, ok = {"error": "Invalid arguments: " + "; ".join(e["msg"] for e in exc.errors()[:3])}, False
        except Exception as exc:  # a tool bug must not take the request down
            logger.warning("tool failed", extra={"tool": call.name, "error_type": type(exc).__name__})
            content, ok = {"error": "The tool failed; try different arguments."}, False
        content, removed = untrusted.neutralise(content)  # free text (notes, tags, names) must not steer the model
        if removed:
            logger.warning("instruction-like text removed from a tool result", extra={"tool": call.name, "removed": removed})
        if timeline is not None:
            timeline.append({"step": "tool", "tool": call.name, "ok": ok, "ms": round((time.perf_counter() - started) * 1000, 1),
                             "result_chars": len(json.dumps(content, default=str)), **({"neutralised": removed} if removed else {})})
        sources.append({"tool": call.name, "args": call.args, "ok": ok})
        if ok:
            evidence.append(untrusted.measured(content))  # numbers typed into notes and names don't count
            evidence.append(call.args)
        results.append(ToolResult(call, content, is_error=not ok))
    return results


def _fit(content: dict[str, Any]) -> dict[str, Any]:
    """Shorten long lists until the result fits MAX_RESULT_CHARS, keeping the most recent items."""
    if len(json.dumps(content, default=str)) <= MAX_RESULT_CHARS:
        return content
    for max_list in (14, 7, 3):
        content = compact(content, max_list)
        if len(json.dumps(content, default=str)) <= MAX_RESULT_CHARS:
            return {**content, "_note": "Long lists were shortened to their most recent items."}
    return {"error": "That result is too large. Ask for a shorter range, or use summarize_metric or get_daily_series."}


def _drive(session: Any, turn: Turn, mode: str, sources: list, evidence: list, usage: dict, rounds: int) -> tuple[Turn, int]:
    timeline, emit = getattr(session, "timeline", None), getattr(session, "emit", None)
    while turn.stop == "tool_use" and rounds > 0:
        turn = session.send_tool_results(_run_calls(turn, mode, sources, evidence, timeline, emit))
        add_usage(usage, turn.usage)
        rounds -= 1
    return turn, rounds


def ask(question: str, mode: str, provider: Provider, history: list[dict[str, Any]] | None = None,
        on_event: Emit | None = None, hint: str | None = None, retry_of: str | None = None) -> dict[str, Any]:
    """Answer ``question``. ``on_event`` (optional) receives progress as it happens: ``{"type": "tool", ...}`` when a
    lookup starts, ``{"type": "text", "delta": ...}`` as the answer is written, and ``{"type": "reset"}`` when text
    shown so far should be discarded (it preceded a tool call, or the answer is being corrected).

    ``hint`` retries a wrong answer (``retry_of``) with the person's note on what was wrong. Lookups from answers they
    rated up for similar questions (``memory``) go into the question message, never the cached system prompt."""
    started = time.perf_counter()
    today = clock.today()
    timeline: list[dict[str, Any]] = []
    plan = router.route(question, history)
    timeline.append({"step": "route", "kind": plan.kind, "topics": plan.topics, "tools": len(plan.tools) if plan.kind == "data" else 0,
                     "ms": round((time.perf_counter() - started) * 1000, 2)})
    if plan.kind == "small_talk":
        return _small_talk(question, mode, provider, plan.reply or "", timeline, started, on_event)
    system = prompt("ask_system.md")
    version = prompt_version(system)
    session = _Timed(provider.start(system, [TOOLS[name] for name in plan.tools]), timeline, on_event)
    sources: list[dict[str, Any]] = []
    evidence: list[Any] = [question]
    usage: dict[str, int] = {}
    hits = memory.safe(memory.search, question, default=[]) if memory_on(plan) else []
    if hits:
        timeline.append({"step": "memory", "hits": [e["id"] for e in hits]})
        memory.safe(memory.mark_used, [e["id"] for e in hits])

    turn = session.send_user(_question_message(question, mode, today, history or [], hits, clean_hint(hint)))
    add_usage(usage, turn.usage)
    turn, left = _drive(session, turn, mode, sources, evidence, usage, MAX_ROUNDS)
    rounds = MAX_ROUNDS - left
    nudged = False

    if turn.stop == "refused":
        answer, check = REFUSED, {"checked": 0, "unsupported": [], "verified": True}
    else:
        answer = turn.text or GAVE_UP
        check = _check(answer, evidence, timeline)
        if not check["verified"] and turn.stop == "done" and plan.about_data and not _used_data(sources):
            # A question about their own data answered with numbers from nowhere: make the model look them up.
            nudged = True
            if on_event:
                on_event({"type": "reset", "reason": "checking"})
            nudge = session.send_user(NUDGE.format(numbers=", ".join(check["unsupported"])))
            add_usage(usage, nudge.usage)
            nudge, left = _drive(session, nudge, mode, sources, evidence, usage, MAX_ROUNDS - rounds)
            rounds = MAX_ROUNDS - left
            if nudge.text and nudge.stop == "done":
                fixed = _check(nudge.text, evidence, timeline)
                if _used_data(sources) or len(fixed["unsupported"]) <= len(check["unsupported"]):  # never a worse guess
                    answer, check, turn = nudge.text, fixed, nudge
        if not check["verified"] and turn.stop == "done" and _used_data(sources):
            # A data answer: look the values up, or drop them. General answers are labelled instead (see kind below).
            if on_event:
                on_event({"type": "reset", "reason": "checking"})
            repair = session.send_user(f"These numbers in your answer are not in any tool result: {', '.join(check['unsupported'])}. "
                                       "Call a tool to get the right values, or remove them. Reply with the corrected answer only.")
            add_usage(usage, repair.usage)
            repair, _ = _drive(session, repair, mode, sources, evidence, usage, REPAIR_ROUNDS)
            if repair.text and repair.stop == "done":
                fixed = grounding.check(repair.text, evidence)
                if len(fixed["unsupported"]) <= len(check["unsupported"]):  # never swap in a worse answer
                    answer, check = repair.text, fixed
            check["repaired"] = True
        if nudged:
            check["nudged"] = True

    kind = answer_kind(sources)
    if kind == "general":
        check["general"] = True  # numbers here are general knowledge, reported as such rather than stripped
    earlier = [h["text"] for h in history or [] if h.get("role") == "user"]
    suggestions = followups.suggest(question, plan.topics, sources, kind, earlier)
    elapsed_ms = (time.perf_counter() - started) * 1000
    latency_ms = round(elapsed_ms)
    timings = summarize_timeline(timeline, round(elapsed_ms, 1))
    return _finish(mode, question, {
        "answer": answer,
        "kind": kind,
        "sources": sources,
        "grounding": check,
        "follow_ups": suggestions,
        "provider": provider.name,
        "model": provider.model,
        "prompt_version": version,
        "privacy": provider.privacy,
        "rounds": rounds,
        "usage": usage,
        "latency_ms": latency_ms,
        "timings": timings,
        "route": "narrowed" if plan.narrowed else "all_tools",
        "memory_hits": [e["id"] for e in hits],
    }, {"rounds": rounds, "route": {"topics": plan.topics, "tools": len(plan.tools), "narrowed": plan.narrowed},
        "repaired": check.get("repaired", False), "nudged": nudged, "summary": timings, "timeline": timeline},
        followup=bool(history) and len(question.split()) <= 6, retry_of=retry_of)


def _finish(mode: str, question: str, result: dict[str, Any], log: dict[str, Any], followup: bool = False,
            retry_of: str | None = None) -> dict[str, Any]:
    """Give the answer an id, log it with that id, and remember it so it can be rated (and its lookups learned)."""
    answer_id = uuid.uuid4().hex
    neutralised = sum(s.get("neutralised", 0) for s in log.get("timeline", []))
    about = {"question": question, "kind": result["kind"], "verified": result["grounding"].get("verified"),
             "sources": [{k: s.get(k) for k in ("tool", "args", "ok")} for s in result["sources"]],
             "memory_hits": result.get("memory_hits", []), "neutralised": neutralised, "followup": followup,
             **({"retry_of": retry_of} if retry_of else {})}
    log_timing({"answer_id": answer_id, "provider": result["provider"], "model": result["model"], "prompt_version": result["prompt_version"],
                "mode": mode, **about, "latency_ms": result["latency_ms"], **log})
    feedback.remember(answer_id, answer=result["answer"], model=result["model"], provider=result["provider"],
                      prompt_version=result["prompt_version"], mode=mode, **about)
    return {"answer_id": answer_id, **result}


def _check(answer: str, evidence: list[Any], timeline: list[dict[str, Any]]) -> dict[str, Any]:
    started = time.perf_counter()
    check = grounding.check(answer, evidence)
    timeline.append({"step": "grounding", "ms": round((time.perf_counter() - started) * 1000, 1)})
    return check


def _used_data(sources: list[dict[str, Any]]) -> bool:
    return any(s["ok"] and s["tool"] not in NOT_DATA for s in sources)


def answer_kind(sources: list[dict[str, Any]]) -> str:
    """Decided from the lookups, not by the model: "general" when no data tool answered, "mixed" when the person's
    data and Signal's research library were both used, else "data"."""
    if not _used_data(sources):
        return "general"
    return "mixed" if any(s["ok"] and s["tool"] == "lookup_science" for s in sources) else "data"


def _small_talk(question: str, mode: str, provider: Provider, reply: str, timeline: list[dict[str, Any]], started: float,
                on_event: Emit | None) -> dict[str, Any]:
    """A fixed reply for greetings, thanks and "what can you do": no model call, so it is instant."""
    if on_event:
        on_event({"type": "text", "delta": reply})
    elapsed_ms = (time.perf_counter() - started) * 1000
    timings = summarize_timeline(timeline, round(elapsed_ms, 1))
    version = prompt_version()
    return _finish(mode, question, {
        "answer": reply, "kind": "general", "sources": [], "grounding": {"checked": 0, "unsupported": [], "verified": True},
        "follow_ups": list(followups.STARTERS), "provider": provider.name, "model": provider.model, "prompt_version": version,
        "privacy": provider.privacy, "rounds": 0, "usage": {}, "latency_ms": round(elapsed_ms), "timings": timings, "route": "small_talk",
        "memory_hits": [],
    }, {"rounds": 0, "route": "small_talk", "repaired": False, "summary": timings, "timeline": timeline})


def summarize_timeline(timeline: list[dict[str, Any]], latency_ms: float) -> dict[str, float]:
    """Where the time went: model calls (split into load / prompt / generate when the provider says), tools, grounding."""
    model = [s for s in timeline if s["step"] == "model"]
    out = {
        "total_ms": latency_ms,
        "model_ms": round(sum(s["ms"] for s in model), 1),
        "model_calls": len(model),
        "tool_ms": round(sum(s["ms"] for s in timeline if s["step"] == "tool"), 1),
        "tool_calls": sum(1 for s in timeline if s["step"] == "tool"),
        "grounding_ms": round(sum(s["ms"] for s in timeline if s["step"] == "grounding"), 1),
        "input_tokens": sum(s.get("input_tokens", 0) for s in model),
        "output_tokens": sum(s.get("output_tokens", 0) for s in model),
    }
    for key in ("load_ms", "prompt_ms", "generate_ms"):
        if any(key in s for s in model):
            out[key] = round(sum(s.get(key, 0) for s in model), 1)
    out["other_ms"] = round(latency_ms - out["model_ms"] - out["tool_ms"] - out["grounding_ms"], 1)
    return out


def log_timing(entry: dict[str, Any]) -> None:
    """One JSON line per question in logs/ask_timings.jsonl (local only; analyse with scripts/ask_timings.py)."""
    try:
        TIMINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        entry = {"timestamp": datetime.now(UTC).isoformat(timespec="seconds"), **entry}
        with TIMINGS_FILE.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
    except OSError as exc:  # timing must never break an answer
        logger.warning("could not write ask timings", extra={"error_type": type(exc).__name__})
