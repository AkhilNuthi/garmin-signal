"""How well Ask Signal is doing, from its own local logs: speed, grounding, repairs, thumbs up/down and learned examples.

Reads ``ask_timings.jsonl`` (one line per question, written by ``llm/agent.py``) and ``ask_feedback.jsonl``
(one line per rating) from the same folder. Only the end of each file is read, malformed lines are skipped and
every field is optional, so old entries (without ``answer_id`` or ``prompt_version``) still count.
"""
from __future__ import annotations

import json
import os
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

MAX_BYTES = 4_000_000  # ~10k questions; older lines are ignored
QUESTION_CHARS = 120
UNKNOWN = "unknown"


def timings_file() -> Path:
    from ..llm import agent  # read at call time so ASK_TIMINGS_FILE and test patches apply

    return Path(agent.TIMINGS_FILE)


def feedback_file() -> Path:
    from ..llm import agent

    configured = getattr(agent, "FEEDBACK_FILE", None) or os.getenv("ASK_FEEDBACK_FILE")
    return Path(configured) if configured else timings_file().parent / "ask_feedback.jsonl"


def read_jsonl(path: Path, max_bytes: int = MAX_BYTES) -> list[dict[str, Any]]:
    """The JSON objects in the last ``max_bytes`` of ``path``; a partial first line and bad lines are skipped."""
    try:
        with path.open("rb") as stream:
            size = stream.seek(0, os.SEEK_END)
            stream.seek(max(0, size - max_bytes))
            raw = stream.read()
    except OSError:
        return []
    lines = raw.split(b"\n")
    if size > max_bytes:
        lines = lines[1:]  # starts mid-line
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except (ValueError, UnicodeDecodeError):
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _when(row: dict[str, Any]) -> datetime | None:
    try:
        when = datetime.fromisoformat(str(row.get("timestamp")))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(p / 100 * (len(ordered) - 1)))]


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def _is_small_talk(row: dict[str, Any]) -> bool:
    route = row.get("route")
    return route == "small_talk" or (isinstance(route, dict) and route.get("kind") == "small_talk")


def _question_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Speed and grounding over questions the model answered (fixed small-talk replies are counted separately)."""
    answered = [r for r in rows if not _is_small_talk(r)]
    latencies = [v for r in answered if (v := _num(r.get("latency_ms"))) is not None]
    verified = [r["verified"] for r in answered if isinstance(r.get("verified"), bool)]
    out_tokens = gen_ms = 0.0
    for r in answered:
        summary = r.get("summary") if isinstance(r.get("summary"), dict) else {}
        tokens, ms = _num(summary.get("output_tokens")), _num(summary.get("generate_ms"))
        if tokens and ms:
            out_tokens, gen_ms = out_tokens + tokens, gen_ms + ms
    return {
        "questions": len(rows),
        "small_talk": len(rows) - len(answered),
        "latency_p50_ms": percentile(latencies, 50),
        "latency_p95_ms": percentile(latencies, 95),
        "verified_rate": _rate(sum(verified), len(verified)),
        "repair_rate": _rate(sum(1 for r in answered if r.get("repaired") is True), len(answered)),
        "tokens_per_s": round(out_tokens / (gen_ms / 1000), 1) if gen_ms else None,
    }


def _feedback_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    up = sum(1 for r in rows if r.get("rating") == "up")
    down = sum(1 for r in rows if r.get("rating") == "down")
    return {"up": up, "down": down, "up_rate": _rate(up, up + down)}


def _memory_stats(questions: list[dict[str, Any]], feedback: list[dict[str, Any]]) -> dict[str, Any]:
    """How often answers used learned examples, and thumbs up with vs without them: the long-run "is it helping" signal."""
    from ..llm import memory

    answered = [r for r in questions if not _is_small_talk(r)]
    used = sum(1 for r in answered if r.get("memory_hits"))
    return {**memory.safe(memory.stats, default={"examples": 0, "corrected": 0}), "used_rate": _rate(used, len(answered)),
            "with_memory": _feedback_stats([r for r in feedback if r.get("memory_hits")]),
            "without_memory": _feedback_stats([r for r in feedback if not r.get("memory_hits")])}


def _latest_per_answer(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """One rating per answer: a changed mind replaces the earlier rating. Ratings without an answer_id all count."""
    keyed: dict[str, dict[str, Any]] = {}
    loose = []
    for r in rows:
        if r.get("rating") not in ("up", "down"):
            continue
        if r.get("answer_id"):
            keyed.pop(str(r["answer_id"]), None)  # re-insert so order follows the latest rating
            keyed[str(r["answer_id"])] = r
        else:
            loose.append(r)
    return sorted([*keyed.values(), *loose], key=lambda r: str(r.get("timestamp", "")))


def _model_key(row: dict[str, Any]) -> tuple[str, str]:
    return (str(row.get("provider") or UNKNOWN), str(row.get("model") or UNKNOWN))


def _breakdown(questions: list[dict[str, Any]], feedback: list[dict[str, Any]], key, feedback_key) -> list[dict[str, Any]]:
    grouped_q: dict[Any, list] = defaultdict(list)
    grouped_f: dict[Any, list] = defaultdict(list)
    for r in questions:
        grouped_q[key(r)].append(r)
    for r in feedback:
        grouped_f[feedback_key(r, grouped_q)].append(r)
    groups = [(k, _question_stats(grouped_q.get(k, [])), _feedback_stats(grouped_f.get(k, []))) for k in {*grouped_q, *grouped_f}]
    return sorted(groups, key=lambda g: -g[1]["questions"])


def health(days: int = 7, recent: int = 5, show_questions: bool = True, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    since = now - timedelta(days=days)

    def in_window(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [r for r in rows if (when := _when(r)) is not None and when >= since]

    questions = in_window(read_jsonl(timings_file()))
    feedback = _latest_per_answer(in_window(read_jsonl(feedback_file())))

    def feedback_model(row: dict[str, Any], grouped: dict) -> tuple[str, str]:
        if row.get("provider"):
            return _model_key(row)
        model = str(row.get("model") or UNKNOWN)  # feedback lines carry the model but maybe not the provider
        return next((k for k in grouped if k[1] == model), (UNKNOWN, model))

    by_model = [{"provider": k[0], "model": k[1], **q, **f}
                for k, q, f in _breakdown(questions, feedback, _model_key, feedback_model)]
    by_prompt = [{"prompt_version": k, **q, **f}
                 for k, q, f in _breakdown(questions, feedback, lambda r: str(r.get("prompt_version") or UNKNOWN),
                                           lambda r, _: str(r.get("prompt_version") or UNKNOWN))]
    downs = [r for r in feedback if r.get("rating") == "down"][-recent:] if recent else []
    recent_down = [{
        "timestamp": r.get("timestamp"), "answer_id": r.get("answer_id"), "model": r.get("model"), "prompt_version": r.get("prompt_version"),
        "question": _truncate(r.get("question")) if show_questions else None,
    } for r in reversed(downs)]
    return {
        "days": days, "since": since.isoformat(timespec="seconds"),
        **_question_stats(questions), "feedback": _feedback_stats(feedback), "memory": _memory_stats(questions, feedback),
        "by_model": by_model, "by_prompt_version": by_prompt, "recent_down": recent_down,
    }


def _truncate(text: Any) -> str | None:
    if not isinstance(text, str):
        return None
    text = " ".join(text.split())
    return text if len(text) <= QUESTION_CHARS else text[: QUESTION_CHARS - 1].rstrip() + "…"
