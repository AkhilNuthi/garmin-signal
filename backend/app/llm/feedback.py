"""Thumbs up / down on Ask Signal answers, written to logs/ask_feedback.jsonl (local only).

Each answer gets an ``answer_id``. The question and answer behind recent ids are kept in a small in-memory LRU,
so a rating is stored with exactly what was asked and answered, and the client can't put words in the log.
After a restart older answers can no longer be rated. ``scripts/feedback_to_evals.py`` turns thumbs-down
entries into draft eval items for review.
"""
from __future__ import annotations

import json
import os
import threading
from collections import OrderedDict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..observability import logger

RECENT_MAX = 200
_recent: OrderedDict[str, dict[str, Any]] = OrderedDict()
_lock = threading.Lock()


def feedback_file() -> Path:
    """ASK_FEEDBACK_FILE, or ask_feedback.jsonl next to the timings log."""
    from .agent import TIMINGS_FILE

    return Path(os.getenv("ASK_FEEDBACK_FILE") or TIMINGS_FILE.parent / "ask_feedback.jsonl")


def remember(answer_id: str, **answer: Any) -> None:
    """Keep what an answer was about, so a later rating can be stored with it. Oldest entries drop out first."""
    with _lock:
        _recent[answer_id] = answer
        _recent.move_to_end(answer_id)
        while len(_recent) > RECENT_MAX:
            _recent.popitem(last=False)


def recall(answer_id: str) -> dict[str, Any] | None:
    with _lock:
        return _recent.get(answer_id)


def record(answer_id: str, rating: str, comment: str | None) -> dict[str, Any] | None:
    """Append one rating. None when the answer is unknown (too old, or from before a restart). Raises OSError."""
    answer = recall(answer_id)
    if answer is None:
        return None
    entry = {"timestamp": datetime.now(UTC).isoformat(timespec="seconds"), "answer_id": answer_id, "rating": rating,
             "comment": (comment or "").strip() or None,
             **{k: answer.get(k) for k in ("question", "answer", "kind", "model", "provider", "prompt_version", "mode")}}
    path = feedback_file()
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
    logger.info("ask feedback saved")
    return entry
