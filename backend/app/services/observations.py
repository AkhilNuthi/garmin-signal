"""Week-over-week observed changes. Descriptive only; they never claim a cause."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from .common import mean

INTERPRETATION = "Observed change; this does not establish what caused it."


def _change(label: str, current: float, previous: float, unit: str, threshold: float) -> dict[str, str]:
    delta = current - previous
    if abs(delta) < threshold:
        title, direction = f"{label} stayed close to the prior 7 days", "flat"
    else:
        direction = "up" if delta > 0 else "down"
        title = f"{label} {direction} {abs(delta):.1f} {unit} vs the prior 7 days"
    return {"title": title, "direction": direction,
            "detail": f"{current:.1f} {unit} in the last 7 days vs {previous:.1f} {unit} before",
            "interpretation": INTERPRETATION}


def observed_patterns(activities: list[dict[str, Any]], daily: list[dict[str, Any]], today: date) -> list[dict[str, str]]:
    recent_start = (today - timedelta(days=6)).isoformat()
    previous_start = (today - timedelta(days=13)).isoformat()
    end = today.isoformat()

    def in_recent(day: str) -> bool:
        return recent_start <= day <= end

    def in_previous(day: str) -> bool:
        return previous_start <= day < recent_start

    patterns: list[dict[str, str]] = []
    cur = sum(a.get("duration_seconds") or 0 for a in activities if in_recent(a["start_date"])) / 3600
    prev = sum(a.get("duration_seconds") or 0 for a in activities if in_previous(a["start_date"])) / 3600
    if cur or prev:
        patterns.append(_change("Training time", cur, prev, "hours", 0.15))
    for label, key, unit, scale, threshold in (
        ("Average HRV", "hrv_ms", "ms", 1, 1.0),
        ("Average sleep", "sleep_seconds", "hours", 3600, 0.15),
        ("Resting HR", "resting_hr", "bpm", 1, 1.0),
    ):
        current = mean(m.get(key) for m in daily if in_recent(m["metric_date"]))
        previous = mean(m.get(key) for m in daily if in_previous(m["metric_date"]))
        if current is not None and previous is not None:
            patterns.append(_change(label, current / scale, previous / scale, unit, threshold))
    return patterns
