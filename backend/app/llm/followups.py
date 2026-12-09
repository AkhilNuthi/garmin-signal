"""Two or three suggested follow-up questions after an answer, chosen without a model call.

They come from what the answer actually used: the metric and window of its lookups ("And the week before?"
after a last-week answer), then the question's topics. A general-knowledge answer is followed by a suggestion
to look at the person's own numbers. Deterministic, so the same answer always offers the same chips.
"""
from __future__ import annotations

import re
from typing import Any

MAX = 3
# Words that don't change what a question asks. Time words ("this", "last", "month") are kept: they do.
_FILLER = frozenset({"what", "was", "were", "is", "are", "my", "i", "did", "do", "does", "how", "the", "a", "an", "in", "on",
                     "of", "to", "it", "and", "me", "with", "for", "over", "has", "have", "been", "at", "about", "tell",
                     "show", "give", "please"})
LABELS = {
    "hrv_ms": "HRV", "resting_hr": "resting heart rate", "sleep_score": "sleep score", "sleep_hours": "sleep",
    "deep_sleep_hours": "deep sleep", "rem_sleep_hours": "REM sleep", "body_battery": "Body Battery", "stress": "stress",
    "steps": "steps", "training_load": "training load", "run_km": "running distance", "distance_km": "distance",
    "active_minutes": "active minutes", "intensity_minutes": "intensity minutes", "vo2max": "VO2 max", "mood": "mood",
    "energy": "energy", "pace_s_per_km": "running pace", "activity_count": "number of workouts",
}
# What to ask next about each topic, most useful first.
BY_TOPIC = {
    "recovery": ("How has my HRV trended over the last 4 weeks?", "Which night did I sleep best last week?",
                 "Does my training load affect my sleep score?"),
    "training": ("How does this week's training load compare with last week?", "What was my longest run in the last 90 days?",
                 "How many km did I run this month?"),
    "journal": ("Is my HRV different after days I tag alcohol?", "How has my mood been this month?",
                "What did I write in my journal last week?"),
    "steps": ("How many steps did I average last week?", "How far around the Earth have I walked?", "What's my longest step streak?"),
    "weather": ("Does heat slow me down?", "Which of my recent runs was the hottest?"),
    "forecast": ("What's my HRV forecast for tomorrow?",),
    "research": ("What does research say about alcohol and HRV?", "How much sleep do athletes need?"),
}
# After a general answer, the natural next step is the person's own numbers.
MINE = {
    "recovery": "What has my HRV been like over the last 2 weeks?",
    "training": "How did my training load look last week?",
    "journal": "How has my mood been this month?",
    "steps": "How many steps did I average last week?",
    "weather": "Does heat slow me down?",
}
STARTERS = ("How did I sleep last week compared with the week before?", "What was my training load last week?",
            "Is my HRV different the day after I tag alcohol?")
_NEXT_WINDOW = {
    "last_week": "And the week before?", "this_week": "How does that compare with last week?",
    "this_month": "How does that compare with last month?", "last_month": "And the month before?",
    "yesterday": "And the day before?", "last_7_days": "How does that compare with the 7 days before?",
}


def _from_lookups(sources: list[dict[str, Any]]) -> list[str]:
    out = []
    for source in sources:
        args = source.get("args") or {}
        metric, window = args.get("metric"), args.get("window")
        if not source.get("ok") or not isinstance(metric, str):
            continue
        if isinstance(window, str) and window in _NEXT_WINDOW:
            out.append(_NEXT_WINDOW[window])
        label = LABELS.get(metric)
        if label and window != "last_90_days":
            out.append(f"How has my {label} changed over the last 90 days?")
        break  # the first metric lookup is the answer's subject
    return out


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _FILLER}


def _already_asked(text: str, asked: list[set[str]]) -> bool:
    """True when every meaningful word of ``text`` is in a question already asked: "What was my longest run in the last
    90 days?" repeats "What was my longest run in the last 90 days, and how fast was it?"."""
    words = _words(text)
    return any(words <= a for a in asked)


def suggest(question: str, topics: list[str], sources: list[dict[str, Any]], kind: str,
            earlier: list[str] | None = None) -> list[str]:
    """Up to MAX follow-up questions, never repeating this question or an ``earlier`` one in the conversation."""
    data_topics = [t for t in topics if t != "research"]
    candidates: list[str] = []
    if kind == "general":
        candidates += [MINE[t] for t in data_topics if t in MINE]
    else:
        candidates += _from_lookups(sources)
    for topic in data_topics + (["research"] if "research" in topics else []):
        candidates += BY_TOPIC.get(topic, ())
    candidates += STARTERS
    asked = [_words(q) for q in [question, *(earlier or [])]]
    out: list[str] = []
    for text in candidates:
        if text not in out and not _already_asked(text, asked):
            out.append(text)
    return out[:MAX]
