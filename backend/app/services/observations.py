"""Week-over-week observed changes. Descriptive only; they never claim a cause.

A change counts as meaningful only when it exceeds the smallest worthwhile change
(SWC): half of the athlete's own standard deviation over the prior baseline
(Hopkins 2000; Buchheit 2014). Daily metrics use the SD of daily values over the 60
days before the comparison window; training time uses the SD of weekly totals over
the 8 weeks before it. Until there's enough history, a fixed fallback threshold is
used and labelled. See docs/methodology/observations.md.
"""
from __future__ import annotations

from datetime import date, timedelta
from statistics import stdev
from typing import Any

from .common import mean

INTERPRETATION = "Observed change; this does not establish what caused it."
SWC_FACTOR = 0.5
BASELINE_DAYS = 60
BASELINE_WEEKS = 8
MIN_DAILY_VALUES = 14
MIN_WEEKS = 4


def _change(label: str, current: float, previous: float, unit: str, threshold: float, personal: bool) -> dict[str, Any]:
    delta = current - previous
    if abs(delta) < threshold:
        title, direction = f"{label} stayed within your normal variation", "flat"
    else:
        direction = "up" if delta > 0 else "down"
        title = f"{label} {direction} {abs(delta):.1f} {unit} vs the prior 7 days"
    basis = (f"meaningful change ≥ {threshold:.1f} {unit} (½ SD of your own history)" if personal
             else f"meaningful change ≥ {threshold:.1f} {unit} (default until there's enough history)")
    return {"title": title, "direction": direction,
            "detail": f"{current:.1f} {unit} in the last 7 days vs {previous:.1f} {unit} before; {basis}",
            "interpretation": INTERPRETATION, "threshold": round(threshold, 2), "personal_threshold": personal}


def _swc(values: list[float], minimum: int, fallback: float) -> tuple[float, bool]:
    if len(values) >= minimum and (sd := stdev(values)) > 0:
        return SWC_FACTOR * sd, True
    return fallback, False


def observed_patterns(activities: list[dict[str, Any]], daily: list[dict[str, Any]], today: date) -> list[dict[str, Any]]:
    recent_start = (today - timedelta(days=6)).isoformat()
    previous_start = (today - timedelta(days=13)).isoformat()
    end = today.isoformat()

    def in_recent(day: str) -> bool:
        return recent_start <= day <= end

    def in_previous(day: str) -> bool:
        return previous_start <= day < recent_start

    patterns: list[dict[str, Any]] = []
    cur = sum(a.get("duration_seconds") or 0 for a in activities if in_recent(a["start_date"])) / 3600
    prev = sum(a.get("duration_seconds") or 0 for a in activities if in_previous(a["start_date"])) / 3600
    if cur or prev:
        weeks = []
        for n in range(BASELINE_WEEKS):
            hi = today - timedelta(days=14 + 7 * n)
            lo = hi - timedelta(days=6)
            weeks.append(sum(a.get("duration_seconds") or 0 for a in activities
                             if lo.isoformat() <= a["start_date"] <= hi.isoformat()) / 3600)
        first = min((a["start_date"] for a in activities), default=end)
        weeks = [w for n, w in enumerate(weeks) if (today - timedelta(days=14 + 7 * n + 6)).isoformat() >= first]
        threshold, personal = _swc(weeks, MIN_WEEKS, 0.15)
        patterns.append(_change("Training time", cur, prev, "hours", threshold, personal))

    baseline_start = (today - timedelta(days=13 + BASELINE_DAYS)).isoformat()
    for label, key, unit, scale, fallback in (
        ("Average HRV", "hrv_ms", "ms", 1, 1.0),
        ("Average sleep", "sleep_seconds", "hours", 3600, 0.15),
        ("Resting HR", "resting_hr", "bpm", 1, 1.0),
    ):
        current = mean(m.get(key) for m in daily if in_recent(m["metric_date"]))
        previous = mean(m.get(key) for m in daily if in_previous(m["metric_date"]))
        if current is not None and previous is not None:
            history = [m[key] / scale for m in daily
                       if baseline_start <= m["metric_date"] < previous_start and m.get(key) is not None]
            threshold, personal = _swc(history, MIN_DAILY_VALUES, fallback)
            patterns.append(_change(label, current / scale, previous / scale, unit, threshold, personal))
    return patterns
