"""Recovery trends and Signal's transparent readiness heuristic.

Readiness is *Signal's own estimate*, not Garmin Training Readiness (which the
Personal API does not expose). Every component, reference and weight is returned
so the UI can show exactly how the number was built.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from .common import mean, median_or_none, round_or_none

METHOD = "signal_heuristic_v1"
BASELINE_DAYS = 30
MIN_BASELINE_VALUES = 7

WEIGHTS = {"hrv": 0.35, "sleep": 0.30, "resting_hr": 0.20, "body_battery": 0.15}
HRV_RATIO_FLOOR, HRV_RATIO_FULL = 0.80, 0.97
RHR_DELTA_FULL, RHR_DELTA_FLOOR = 0.0, 7.0
SCORE_FLOOR = 20.0
LABELS = ((75, "Ready"), (55, "Steady"), (0, "Go easy"))


def _scale(value: float, worst: float, best: float) -> float:
    """Linear map onto SCORE_FLOOR..100 (works for ascending or descending ranges)."""
    if best == worst:
        return 100.0
    fraction = (value - worst) / (best - worst)
    return SCORE_FLOOR + max(0.0, min(1.0, fraction)) * (100 - SCORE_FLOOR)


def _history(rows: list[dict[str, Any]], day: str, key: str) -> list[float]:
    start = (date.fromisoformat(day) - timedelta(days=BASELINE_DAYS)).isoformat()
    return [r[key] for r in rows if start <= r["metric_date"] < day and r.get(key) is not None]


def readiness(row: dict[str, Any] | None, history: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Score one day using only data recorded before it as the personal baseline."""
    if not row:
        return None
    day = row["metric_date"]
    components: list[dict[str, Any]] = []

    hrv = row.get("hrv_ms")
    if hrv is not None:
        low, high = row.get("hrv_balanced_low"), row.get("hrv_balanced_high")
        if low and high:
            reference, ref_label = (low + high) / 2, f"{low:.0f}–{high:.0f} ms (Garmin baseline)"
        else:
            past = _history(history, day, "hrv_ms")
            reference = median_or_none(past) if len(past) >= MIN_BASELINE_VALUES else None
            ref_label = f"{reference:.0f} ms (your 30-day median)" if reference else None
        if reference:
            components.append({"key": "hrv", "label": "HRV", "value": round(hrv), "unit": "ms", "reference": ref_label,
                               "score": round(_scale(hrv / reference, HRV_RATIO_FLOOR, HRV_RATIO_FULL))})

    if row.get("sleep_score") is not None:
        components.append({"key": "sleep", "label": "Sleep score", "value": round(row["sleep_score"]), "unit": "",
                           "reference": "Garmin sleep score", "score": round(max(SCORE_FLOOR, min(100.0, row["sleep_score"])))})

    rhr = row.get("resting_hr")
    if rhr is not None:
        past = _history(history, day, "resting_hr")
        if len(past) >= MIN_BASELINE_VALUES:
            baseline = median_or_none(past)
            components.append({"key": "resting_hr", "label": "Resting HR", "value": round(rhr), "unit": "bpm",
                               "reference": f"{baseline:.0f} bpm (your 30-day median)",
                               "score": round(_scale(rhr - baseline, RHR_DELTA_FLOOR, RHR_DELTA_FULL))})

    if row.get("bb_high") is not None:
        components.append({"key": "body_battery", "label": "Body Battery peak", "value": round(row["bb_high"]), "unit": "",
                           "reference": "Highest level today", "score": round(max(SCORE_FLOOR, min(100.0, row["bb_high"])))})

    if len(components) < 2:
        return None
    total_weight = sum(WEIGHTS[c["key"]] for c in components)
    for c in components:
        c["weight"] = round(WEIGHTS[c["key"]] / total_weight, 2)
    score = round(sum(c["score"] * WEIGHTS[c["key"]] for c in components) / total_weight)
    label = next(text for threshold, text in LABELS if score >= threshold)
    return {"date": day, "score": score, "label": label, "method": METHOD, "components": components}


def readiness_by_day(daily: list[dict[str, Any]], since: str | None = None) -> dict[str, dict[str, Any]]:
    """Readiness for each day on/after ``since`` (earlier rows still serve as baseline history)."""
    ordered = sorted(daily, key=lambda r: r["metric_date"])
    return {r["metric_date"]: result for r in ordered
            if (since is None or r["metric_date"] >= since) and (result := readiness(r, ordered))}


def latest_row(daily: list[dict[str, Any]], today: date, *keys: str) -> dict[str, Any] | None:
    """Most recent row on/before today that has any of ``keys``."""
    for row in sorted(daily, key=lambda r: r["metric_date"], reverse=True):
        if row["metric_date"] <= today.isoformat() and any(row.get(k) is not None for k in keys):
            return row
    return None


def recovery_view(daily: list[dict[str, Any]], *, days: int, today: date) -> dict[str, Any]:
    start = (today - timedelta(days=days - 1)).isoformat()
    window = [r for r in sorted(daily, key=lambda r: r["metric_date"]) if start <= r["metric_date"] <= today.isoformat()]
    latest = latest_row(daily, today, "hrv_ms", "sleep_score", "resting_hr", "bb_high")
    scores = readiness_by_day(daily, since=min(start, latest["metric_date"]) if latest else start)
    rhr_baseline = {r["metric_date"]: median_or_none(_history(daily, r["metric_date"], "resting_hr")) for r in window}
    current = scores.get(latest["metric_date"]) if latest else None

    def avg(key: str, scale: float = 1) -> float | None:
        value = mean(r.get(key) for r in window)
        return round_or_none(value / scale if value is not None else None)

    return {
        "days": days,
        "readiness": {"current": current, "series": [{"date": d, "score": scores[d]["score"]} for d in (r["metric_date"] for r in window) if d in scores]},
        "hrv": [{"date": r["metric_date"], "value": r.get("hrv_ms"), "weekly_avg": r.get("hrv_weekly_avg"),
                 "band_low": r.get("hrv_balanced_low"), "band_high": r.get("hrv_balanced_high"), "status": r.get("hrv_status")}
                for r in window if r.get("hrv_ms") is not None or r.get("hrv_weekly_avg") is not None],
        "sleep": [{"date": r["metric_date"], "score": r.get("sleep_score"), "seconds": r.get("sleep_seconds"),
                   "deep": r.get("deep_s"), "light": r.get("light_s"), "rem": r.get("rem_s"), "awake": r.get("awake_s"),
                   "need_minutes": r.get("sleep_need_min"), "qualifier": r.get("sleep_qualifier")}
                  for r in window if r.get("sleep_seconds")],
        "resting_hr": [{"date": r["metric_date"], "value": r["resting_hr"], "baseline": round_or_none(rhr_baseline.get(r["metric_date"]))}
                       for r in window if r.get("resting_hr") is not None],
        "stress": [{"date": r["metric_date"], "avg": r["stress"], "qualifier": r.get("stress_qualifier")}
                   for r in window if r.get("stress") is not None],
        "body_battery": [{"date": r["metric_date"], "high": r.get("bb_high"), "low": r.get("bb_low"),
                          "charged": r.get("bb_charged"), "drained": r.get("bb_drained")}
                         for r in window if r.get("bb_high") is not None],
        "averages": {
            "hrv_ms": avg("hrv_ms"), "sleep_hours": avg("sleep_seconds", 3600), "sleep_score": avg("sleep_score"),
            "resting_hr": avg("resting_hr"), "stress": avg("stress"), "respiration": avg("respiration_avg"),
            "spo2": avg("spo2_avg"), "bb_high": avg("bb_high"),
        },
        "weights": WEIGHTS,
    }
