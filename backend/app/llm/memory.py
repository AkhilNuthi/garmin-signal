"""Ask Signal learns from thumbs up: the tool plan behind a good answer, reused as a guide for similar questions.

Stores *lookups*, never answer text: numbers go stale and would poison grounding. An example is keyed by its
**signature**, the tools called with their meaningful arguments and every time argument replaced by ``<window>``, so
"steps last week", "steps in October" and "steps the week before last" are one lesson. Up to three distinct
phrasings per example make retrieval match more ways of asking. Strength grows with each thumbs up (+1, +2 when it
came from a corrected retry), shrinks by 2 for a thumbs down on an answer that used it, and the example is dropped at 0.

``search`` is keyword IDF scoring like ``agent/science.py`` (no embeddings, ~1 ms). Hits go into the question's user
message, never the system prompt, so Ollama's cached prompt prefix stays valid. The file (``logs/ask_memory.json``,
``ASK_MEMORY_FILE``) is one JSON document rewritten atomically. It stays on this computer and isn't in exports.
"""
from __future__ import annotations

import json
import math
import os
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..agent.science import _tokens
from ..agent.tools import TOOLS
from ..observability import logger
from . import untrusted

MAX_EXAMPLES = 150
MAX_PHRASINGS = 3
SAME_WORDING = 0.6     # token Jaccard at or above this is the same wording (and the same question, for conflicts)
MIN_SCORE = 0.3        # weighted overlap below this is unrelated, never injected
SLOT = "<window>"
SUBJECT_ARGS = ("metric", "x", "y", "sport", "tag")  # what a lesson is about: the question must mention each one
# Time arguments become one slot; start/end and day collapse into ``window`` so either spelling is the same lesson.
TIME_ARGS = {"window": "window", "start": "window", "end": "window", "day": "window", "a_window": "a_window",
             "a_start": "a_window", "a_end": "a_window", "b_window": "b_window", "b_start": "b_window", "b_end": "b_window",
             "week_start": "week_start", "days": "days"}
OTHER_SLOTS = {"activity_id": "<activity>", "value": "<value>"}  # specific to one question, never a lesson
# Words that only say *when* (and filler verbs): dropped for matching, so wording is compared without the window.
_TIME_WORDS = {"last", "thi", "next", "week", "weeks", "month", "months", "year", "day", "days", "today", "yesterday", "tonight",
               "night", "ago", "before", "since", "past", "previou", "recent", "recently", "lately", "morning", "weekend", "did",
               "was", "were", "have", "has", "had", "get", "got", "been", "over", "during", "from", "between", "until", "versu", "compared",
               "january", "february", "march", "april", "june", "july", "august", "september", "october", "november", "december",
               "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "sept", "oct", "nov", "dec"}
_lock = threading.Lock()


def memory_file() -> Path:
    """ASK_MEMORY_FILE, or ask_memory.json next to the timings log."""
    from .agent import TIMINGS_FILE

    return Path(os.getenv("ASK_MEMORY_FILE") or TIMINGS_FILE.parent / "ask_memory.json")


def words(text: str) -> set[str]:
    return {t for t in _tokens(text) if t not in _TIME_WORDS and not t.isdigit()}


def _jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# --- the plan and its signature ---------------------------------------------------------------

def plan(sources: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """The successful lookups with time arguments slotted, sorted and de-duplicated. None if free text in an argument
    reads like an instruction (it would be shown to the model later)."""
    calls: dict[str, dict[str, Any]] = {}
    for source in sources:
        if not source.get("ok") or source.get("tool") not in TOOLS:
            continue
        args: dict[str, Any] = {}
        for key, value in sorted((source.get("args") or {}).items()):
            if value is None:
                continue
            if key in TIME_ARGS:
                args[TIME_ARGS[key]] = SLOT
            elif key in OTHER_SLOTS:
                args[key] = OTHER_SLOTS[key]
            elif isinstance(value, (str, int, float, bool)):
                text = str(value)[:60]
                if untrusted.clean_text(text)[1]:
                    return None
                args[key] = value if not isinstance(value, str) else text
        call = {"tool": source["tool"], "args": dict(sorted(args.items()))}
        calls[_call_text(call)] = call
    return [calls[k] for k in sorted(calls)]


def _call_text(call: dict[str, Any]) -> str:
    return f"{call['tool']}({', '.join(f'{k}={v}' for k, v in call['args'].items())})"


def signature(tools: list[dict[str, Any]]) -> str:
    return "; ".join(_call_text(c) for c in tools)


# --- the store ----------------------------------------------------------------------------

def load() -> list[dict[str, Any]]:
    """Every stored example. A missing or unreadable file is an empty memory; examples for removed tools are dropped."""
    try:
        data = json.loads(memory_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    examples = data.get("examples") if isinstance(data, dict) else None
    return [e for e in examples or [] if isinstance(e, dict) and e.get("tools") and all(c.get("tool") in TOOLS for c in e["tools"])]


def _save(examples: list[dict[str, Any]]) -> None:
    path = memory_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": 1, "examples": examples}, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def qualifies(answer: dict[str, Any]) -> bool:
    """Only verified data answers with nothing injected removed, asked on their own (a bare "and the week before?" is no lesson)."""
    return (answer.get("kind") in ("data", "mixed") and answer.get("verified") is True and not answer.get("neutralised")
            and not answer.get("followup") and bool(answer.get("question")))


def learn(answer: dict[str, Any]) -> dict[str, Any] | None:
    """A thumbs up: store or strengthen the example for this answer's plan. Returns the example, or None if not stored."""
    question = " ".join(str(answer.get("question") or "").split())
    if not qualifies(answer) or untrusted.clean_text(question)[1]:
        return None
    tools = plan(answer.get("sources") or [])
    if not tools:
        return None
    sig, corrected, now = signature(tools), bool(answer.get("retry_of")), _now()
    asked = words(question)
    with _lock:
        examples = load()
        example = next((e for e in examples if e["signature"] == sig), None)
        if example:
            example["strength"] += 2 if corrected else 1
            example["last_used"] = now
            if corrected:
                example["source"] = "corrected"
            if all(_jaccard(asked, words(p)) < SAME_WORDING for p in example["phrasings"]):
                example["phrasings"] = [*example["phrasings"], question][-MAX_PHRASINGS:]
        else:
            rival = max((e for e in examples if any(_jaccard(asked, words(p)) >= SAME_WORDING for p in e["phrasings"])),
                        key=lambda e: e["strength"], default=None)
            if rival and (corrected or rival["strength"] <= 1):  # the same question, a better plan: replace the old lesson
                examples.remove(rival)
            example = {"id": uuid.uuid4().hex[:12], "signature": sig, "tools": tools, "phrasings": [question],
                       "strength": 3 if corrected else 1, "source": "corrected" if corrected else "thumbs_up",
                       "created": now, "last_used": now, "prompt_version": answer.get("prompt_version"), "model": answer.get("model")}
            examples.append(example)
        while len(examples) > MAX_EXAMPLES:
            examples.remove(min(examples, key=lambda e: (e["strength"], e["last_used"])))
        _save(examples)
    logger.info("ask memory: example stored", extra={"strength": example["strength"], "source": example["source"]})
    return example


def penalise(ids: list[str]) -> None:
    """A thumbs down on an answer that used these examples: strength -2 each, dropped at 0."""
    if not ids:
        return
    with _lock:
        examples = load()
        for e in examples:
            if e["id"] in ids:
                e["strength"] -= 2
        _save([e for e in examples if e["strength"] > 0])


def delete(example_id: str) -> bool:
    with _lock:
        examples = load()
        kept = [e for e in examples if e["id"] != example_id]
        if len(kept) == len(examples):
            return False
        _save(kept)
        return True


def clear() -> None:
    with _lock:
        _save([])


# --- retrieval ----------------------------------------------------------------------------

def search(question: str, n: int = 2) -> list[dict[str, Any]]:
    """The best ``n`` examples for ``question`` (one per signature), strongest first among equals; unrelated ones never."""
    examples = load()
    asked = words(question)
    if not examples or not asked:
        return []
    docs = [[words(p) for p in e["phrasings"]] for e in examples]
    df: dict[str, int] = {}
    for doc in docs:
        for token in set().union(*doc):
            df[token] = df.get(token, 0) + 1
    total = len(docs)
    unseen = math.log(1 + total)  # a word no example has weighs like the rarest known word

    def idf(token: str) -> float:
        return math.log(1 + total / df[token]) if token in df else unseen

    mentioned = set(_tokens(question.replace("_", " ")))
    scored = []
    for example, phrasings in zip(examples, docs, strict=True):
        if not _about(example, mentioned):
            continue
        # Weighted Jaccard with the best phrasing: shared words / all words, each weighted by how rare it is.
        best = max(sum(idf(t) for t in asked & p) / sum(idf(t) for t in asked | p) for p in phrasings)
        if best >= MIN_SCORE:
            scored.append((best * (1 + math.log(max(1, example["strength"]))), example))
    scored.sort(key=lambda s: -s[0])
    hits, seen = [], set()
    for _, example in scored:
        if example["signature"] not in seen:
            seen.add(example["signature"])
            hits.append(example)
    return hits[:n]


def _about(example: dict[str, Any], mentioned: set[str]) -> bool:
    """False when the example looks up a metric, sport or tag the question never mentions ("floors" is not a steps lesson)."""
    for call in example["tools"]:
        for key in SUBJECT_ARGS:
            value = call["args"].get(key)
            if isinstance(value, str) and not set(_tokens(value.replace("_", " "))) & mentioned:
                return False
    return True


def mark_used(ids: list[str]) -> None:
    if not ids:
        return
    with _lock:
        examples = load()
        now = _now()
        for e in examples:
            if e["id"] in ids:
                e["last_used"] = now
        _save(examples)


def prompt_block(hits: list[dict[str, Any]]) -> str:
    lines = ["Questions like this were answered well before with these lookups (use as a guide, adapt windows to this question):"]
    lines += [f"Q: {e['phrasings'][-1]} → {'; '.join(_call_text(c) for c in e['tools'])}" for e in hits]
    return "\n".join(lines)


def stats() -> dict[str, Any]:
    examples = load()
    return {"examples": len(examples), "corrected": sum(1 for e in examples if e.get("source") == "corrected")}


def safe(fn, *args: Any, default: Any = None) -> Any:
    """Memory must never break an answer or a rating."""
    try:
        return fn(*args)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.warning("ask memory failed", extra={"error_type": type(exc).__name__})
        return default

