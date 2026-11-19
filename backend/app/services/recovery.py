"""Recovery trends and Signal's readiness estimate.

Readiness is *Signal's own estimate*, not Garmin Training Readiness (which the
Personal API does not expose). The physiological parts follow published practice:

* HRV: the 7-day rolling mean of ln(rMSSD) is compared with the athlete's own
  normal range over the 60 days before that window, mean ± the smallest worthwhile change (SWC = ½ SD)
  (Plews et al. 2013; Kiviniemi et al. 2007; Buchheit 2014).
* Resting HR: today's value against the same kind of personal normal range (Buchheit 2014).
* Sleep: Garmin's sleep score, plus duration against Garmin's sleep need or the
  7-hour adult minimum (Watson et al. 2015).
* Body Battery: Garmin/Firstbeat value passed through.

How those parts are combined (the weights and the 20–100 scoring ramps) is Signal's
heuristic and is labelled as such. Every component, reference and weight is returned
so the UI can show exactly how the number was built. See docs/methodology/readiness.md.
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from statistics import mean as _mean
from statistics import stdev
from typing import Any

from .common import mean, round_or_none
from .methods import method

METHOD = "signal_readiness_v2"
BASELINE_DAYS = 60
MIN_BASELINE_VALUES = 14
ROLLING_DAYS = 7
MIN_ROLLING_VALUES = 3
SWC_FACTOR = 0.5
ADULT_SLEEP_MIN_H = 7.0

WEIGHTS = {"hrv": 0.35, "sleep": 0.20, "sleep_duration": 0.10, "resting_hr": 0.20, "body_battery": 0.15}
# Scoring ramps, in SD units of the personal baseline: full marks inside the normal range,
# the floor two SDs out. HRV is penalised when low, resting HR when high.
HRV_Z_FULL, HRV_Z_FLOOR = -SWC_FACTOR, -2.0
RHR_Z_FULL, RHR_Z_FLOOR = SWC_FACTOR, 2.0
GARMIN_BAND_FLOOR, GARMIN_BAND_FULL = 0.85, 1.0
SLEEP_RATIO_FLOOR, SLEEP_RATIO_FULL = 0.7, 1.0
SCORE_FLOOR = 20.0
LABELS = ((75, "Ready"), (55, "Steady"), (0, "Go easy"))


def _scale(value: float, worst: float, best: float) -> float:
    """Linear map onto SCORE_FLOOR..100 (works for ascending or descending ranges)."""
    if best == worst:
        return 100.0
    fraction = (value - worst) / (best - worst)
    return SCORE_FLOOR + max(0.0, min(1.0, fraction)) * (100 - SCORE_FLOOR)


def _history(rows: list[dict[str, Any]], day: str, key: str) -> list[float]:
    """Values of ``key`` in the BASELINE_DAYS before ``day`` (the day itself excluded)."""
    start = (date.fromisoformat(day) - timedelta(days=BASELINE_DAYS)).isoformat()
    return [r[key] for r in rows if start <= r["metric_date"] < day and r.get(key) is not None]


def _rolling(rows: list[dict[str, Any]], row: dict[str, Any], key: str) -> list[float]:
    """Values of ``key`` in the ROLLING_DAYS window ending on (and including) ``row``'s day."""
    day = row["metric_date"]
    start = (date.fromisoformat(day) - timedelta(days=ROLLING_DAYS - 1)).isoformat()
    by_day = {r["metric_date"]: r[key] for r in rows if start <= r["metric_date"] < day and r.get(key) is not None}
    by_day[day] = row[key]
    return list(by_day.values())


def baseline(values: list[float]) -> tuple[float, float] | None:
    """(mean, SD) of a personal baseline, or None when there are too few values."""
    if len(values) < MIN_BASELINE_VALUES:
        return None
    return _mean(values), stdev(values)


def z_score(value: float, centre: float, sd: float) -> float:
    if sd > 0:
        return (value - centre) / sd
    return 0.0 if value == centre else math.copysign(math.inf, value - centre)


def _status(z: float) -> str:
    return "low" if z < -SWC_FACTOR else "high" if z > SWC_FACTOR else "normal"


def _hrv_component(row: dict[str, Any], history: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not row.get("hrv_ms"):
        return None
    recent = [v for v in _rolling(history, row, "hrv_ms") if v > 0]
    if len(recent) < MIN_ROLLING_VALUES:
        return None
    rolling_ln = _mean(math.log(v) for v in recent)
    value = round(math.exp(rolling_ln))
    # The baseline is the 60 days *before* the rolling window, so a bad week can't dilute its own reference.
    window_start = (date.fromisoformat(row["metric_date"]) - timedelta(days=ROLLING_DAYS - 1)).isoformat()
    base = baseline([math.log(v) for v in _history(history, window_start, "hrv_ms") if v > 0])
    if base:
        centre, sd = base
        z = z_score(rolling_ln, centre, sd)
        low, high = math.exp(centre - SWC_FACTOR * sd), math.exp(centre + SWC_FACTOR * sd)
        return {"key": "hrv", "label": "HRV (7-day)", "value": value, "unit": "ms",
                "reference": f"normal {low:.0f}–{high:.0f} ms (60-day ln rMSSD mean ± ½ SD)",
                "z": round(z, 2) if math.isfinite(z) else None, "status": _status(z),
                "score": round(_scale(z, HRV_Z_FLOOR, HRV_Z_FULL))}
    band_low, band_high = row.get("hrv_balanced_low"), row.get("hrv_balanced_high")
    if band_low and band_high:
        # Not enough of our own history yet: lean on Garmin's personal balanced range.
        return {"key": "hrv", "label": "HRV (7-day)", "value": value, "unit": "ms",
                "reference": f"{band_low:.0f}–{band_high:.0f} ms (Garmin balanced range)",
                "z": None, "status": "low" if value < band_low else "high" if value > band_high else "normal",
                "score": round(_scale(value / band_low, GARMIN_BAND_FLOOR, GARMIN_BAND_FULL))}
    return None


def _rhr_component(row: dict[str, Any], history: list[dict[str, Any]]) -> dict[str, Any] | None:
    rhr = row.get("resting_hr")
    base = baseline(_history(history, row["metric_date"], "resting_hr")) if rhr is not None else None
    if not base:
        return None
    centre, sd = base
    z = z_score(rhr, centre, sd)
    return {"key": "resting_hr", "label": "Resting HR", "value": round(rhr), "unit": "bpm",
            "reference": f"normal up to {centre + SWC_FACTOR * sd:.0f} bpm (60-day mean {centre:.0f} bpm + ½ SD)",
            "z": round(z, 2) if math.isfinite(z) else None, "status": _status(z),
            "score": round(_scale(z, RHR_Z_FLOOR, RHR_Z_FULL))}


def _sleep_duration_component(row: dict[str, Any]) -> dict[str, Any] | None:
    if not row.get("sleep_seconds"):
        return None
    hours = row["sleep_seconds"] / 3600
    need = row.get("sleep_need_min")
    target, source = (need / 60, "Garmin sleep need") if need else (ADULT_SLEEP_MIN_H, "adult minimum, AASM/SRS")
    return {"key": "sleep_duration", "label": "Sleep duration", "value": round(hours, 1), "unit": "h",
            "reference": f"{target:.1f} h ({source})",
            "score": round(_scale(hours / target, SLEEP_RATIO_FLOOR, SLEEP_RATIO_FULL))}


def readiness(row: dict[str, Any] | None, history: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Score one day using only data recorded before it as the personal baseline."""
    if not row:
        return None
    components = [c for c in (_hrv_component(row, history),) if c]
    if row.get("sleep_score") is not None:
        components.append({"key": "sleep", "label": "Sleep score", "value": round(row["sleep_score"]), "unit": "",
                           "reference": "Garmin sleep score", "score": round(max(SCORE_FLOOR, min(100.0, row["sleep_score"])))})
    components += [c for c in (_sleep_duration_component(row), _rhr_component(row, history)) if c]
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
    return {"date": row["metric_date"], "score": score, "label": label, "method": METHOD,
            "methodology": method("readiness"), "components": components}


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
    rhr_baseline = {r["metric_date"]: mean(_history(daily, r["metric_date"], "resting_hr")) for r in window}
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
