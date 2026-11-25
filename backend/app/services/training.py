"""Training analytics: volume, load, load balance, zones and records.

Load: Garmin's EPOC-based training load when present. Otherwise a TRIMP estimate,
Edwards (1993) from time in heart-rate zones, or Banister (1991) from average HR
with the athlete's own resting and maximum HR, scaled onto Garmin's scale using
activities that carry both. Load balance: EWMA acute:chronic ratio (Williams et al.
2017) and Banister fitness/fatigue/form. See docs/methodology/training-load.md and
load-balance.md.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from statistics import median
from typing import Any

from .common import days_between, iso, parse, week_start
from .forecast import run_forecast
from .methods import method

ZONES = 5
MIN_CALIBRATION_ACTIVITIES = 5
MIN_MAX_HR_ACTIVITIES = 5
REST_HR_DAYS = 60
# Banister TRIMP weighting, male coefficients (Banister 1991). The female form uses 0.86 and 1.67.
BANISTER_A, BANISTER_B = 0.64, 1.92

ACUTE_DAYS, CHRONIC_DAYS = 7, 28
ACWR_MIN_HISTORY_DAYS = 28
FITNESS_TAU, FATIGUE_TAU = 42, 7

# Gabbett (2016) bands. Their link to injury risk is contested (Impellizzeri et al. 2020),
# so the labels describe load relative to habit and say nothing about risk.
ACWR_BANDS = (
    (0.8, "low", "Below your usual"),
    (1.3, "optimal", "In your usual range"),
    (1.5, "building", "Building fast"),
    (float("inf"), "spike", "Spike"),
)


@dataclass(frozen=True)
class LoadModel:
    """Personal parameters for estimating load when Garmin doesn't supply it."""
    rest_hr: float | None = None
    max_hr: float | None = None
    factors: dict[str, float] = field(default_factory=dict)  # TRIMP → Garmin scale, per estimator

    def factor(self, estimator: str) -> float:
        return self.factors.get(estimator, 1.0)


def edwards_trimp(activity: dict[str, Any]) -> float | None:
    """Σ minutes in zone i × i for zones 1–5 (Edwards 1993). Garmin's default zones are Edwards' %HRmax bands."""
    zones = zones_of(activity)
    if not any(zones):
        return None
    return sum((n + 1) * seconds / 60 for n, seconds in enumerate(zones))


def banister_trimp(activity: dict[str, Any], rest_hr: float | None, max_hr: float | None) -> float | None:
    """duration_min × ΔHR × 0.64·e^(1.92·ΔHR), ΔHR = heart-rate reserve fraction (Banister 1991)."""
    avg, seconds = activity.get("average_hr"), activity.get("duration_seconds")
    if not (avg and seconds and rest_hr and max_hr) or max_hr <= rest_hr:
        return None
    reserve = max(0.0, min(1.0, (avg - rest_hr) / (max_hr - rest_hr)))
    return seconds / 60 * reserve * BANISTER_A * math.exp(BANISTER_B * reserve)


def trimp(activity: dict[str, Any], rest_hr: float | None, max_hr: float | None) -> tuple[float, str] | None:
    if (value := edwards_trimp(activity)) is not None:
        return value, "edwards"
    if (value := banister_trimp(activity, rest_hr, max_hr)) is not None:
        return value, "banister"
    return None


def load_model(activities: list[dict[str, Any]], daily: list[dict[str, Any]] | None = None) -> LoadModel:
    """Resting HR (recent median), observed max HR and per-estimator calibration onto Garmin's load scale."""
    rests = [r["resting_hr"] for r in sorted(daily or [], key=lambda r: r["metric_date"]) if r.get("resting_hr")]
    rest_hr = median(rests[-REST_HR_DAYS:]) if rests else None
    peaks = [a["max_hr"] for a in activities if a.get("max_hr")]
    max_hr = float(max(peaks)) if len(peaks) >= MIN_MAX_HR_ACTIVITIES else None
    ratios: dict[str, list[float]] = defaultdict(list)
    for a in activities:
        if a.get("training_load") and (estimate := trimp(a, rest_hr, max_hr)) and estimate[0] > 0:
            ratios[estimate[1]].append(a["training_load"] / estimate[0])
    factors = {k: median(v) for k, v in ratios.items() if len(v) >= MIN_CALIBRATION_ACTIVITIES}
    return LoadModel(rest_hr=rest_hr, max_hr=max_hr, factors=factors)


def activity_load(activity: dict[str, Any], model: LoadModel) -> tuple[float, str]:
    if activity.get("training_load") is not None:
        return float(activity["training_load"]), "garmin"
    estimate = trimp(activity, model.rest_hr, model.max_hr)
    if estimate is None:
        return 0.0, "none"
    value, estimator = estimate
    return value * model.factor(estimator), "estimated"


def zones_of(activity: dict[str, Any]) -> list[float]:
    return [float(activity.get(f"hr_zone_{n}_s") or 0) for n in range(1, ZONES + 1)]


def acwr_band(ratio: float) -> tuple[str, str]:
    for upper, key, label in ACWR_BANDS:
        if ratio < upper:
            return key, label
    return ACWR_BANDS[-1][1], ACWR_BANDS[-1][2]


def ewma(previous: float, value: float, span: int) -> float:
    """Williams et al. (2017): EWMA_t = λ·load_t + (1 − λ)·EWMA_(t−1), λ = 2 / (N + 1)."""
    lam = 2 / (span + 1)
    return lam * value + (1 - lam) * previous


def decay(previous: float, value: float, tau: int) -> float:
    """Banister impulse-response component with time constant τ days (k = 1)."""
    k = math.exp(-1 / tau)
    return previous * k + value * (1 - k)


def load_series(activities: list[dict[str, Any]], start: date, end: date, model: LoadModel) -> dict[str, Any]:
    """Daily load, EWMA acute/chronic (as weekly equivalents), ACWR and Banister fitness/fatigue/form."""
    per_day: dict[str, float] = defaultdict(float)
    for a in activities:
        per_day[a["start_date"]] += activity_load(a, model)[0]
    first_activity = min((a["start_date"] for a in activities), default=None)
    history_start = min(parse(first_activity), start) if first_activity else start
    acute = chronic = fitness = fatigue = 0.0
    form_now = 0.0
    daily, acute_series, chronic_series, fitness_series, fatigue_series = [], [], [], [], []
    for day in days_between(history_start, end):
        load = per_day.get(iso(day), 0.0)
        form_now = fitness - fatigue  # form uses yesterday's values, as in the Performance Manager convention
        acute, chronic = ewma(acute, load, ACUTE_DAYS), ewma(chronic, load, CHRONIC_DAYS)
        fitness, fatigue = decay(fitness, load, FITNESS_TAU), decay(fatigue, load, FATIGUE_TAU)
        if day < start:
            continue
        daily.append({"date": iso(day), "load": round(load, 1)})
        acute_series.append({"date": iso(day), "value": round(acute * ACUTE_DAYS, 1)})
        chronic_series.append({"date": iso(day), "value": round(chronic * ACUTE_DAYS, 1)})
        fitness_series.append({"date": iso(day), "value": round(fitness, 1)})
        fatigue_series.append({"date": iso(day), "value": round(fatigue, 1)})
    history_days = (end - parse(first_activity)).days + 1 if first_activity else 0
    acute_now = acute_series[-1]["value"] if acute_series else 0
    chronic_now = chronic_series[-1]["value"] if chronic_series else 0
    available = history_days >= ACWR_MIN_HISTORY_DAYS and chronic_now > 0
    ratio = round(acute * ACUTE_DAYS / (chronic * ACUTE_DAYS), 2) if available else None
    band, label = acwr_band(ratio) if ratio is not None else (None, f"Needs {ACWR_MIN_HISTORY_DAYS} days of history")
    return {
        "daily": daily, "acute": acute_series, "chronic": chronic_series,
        "fitness": fitness_series, "fatigue": fatigue_series,
        "acwr": {"ratio": ratio, "band": band, "label": label, "available": available,
                 "acute": acute_now, "chronic": chronic_now},
        "form": {"fitness": round(fitness, 1), "fatigue": round(fatigue, 1), "form": round(form_now, 1),
                 "available": history_days >= FITNESS_TAU},
        "methodology": method("load_balance"),
    }


NO_ROUTE = {"has_track": False, "new_tiles": None, "route_preview": None}


def activity_summary(a: dict[str, Any], model: LoadModel, notes: dict[str, Any] | None = None,
                     route: dict[str, Any] | None = None) -> dict[str, Any]:
    load, source = activity_load(a, model)
    return {
        "activity_id": a["activity_id"], "date": a["start_date"], "start_time": a.get("start_time_local"),
        "sport": a["sport"], "name": a["name"], "duration_seconds": a.get("duration_seconds"),
        "distance_meters": a.get("distance_meters"), "average_hr": a.get("average_hr"), "max_hr": a.get("max_hr"),
        "average_speed": a.get("average_speed"), "calories": a.get("calories"),
        "training_load": round(load, 1) if source != "none" else None, "load_source": source,
        "te_aerobic": a.get("training_effect"), "te_anaerobic": a.get("anaerobic_te"), "te_label": a.get("te_label"),
        "zones_s": zones_of(a), "elevation_gain_m": a.get("elevation_gain_m"), "cadence_spm": a.get("cadence_spm"),
        "steps": a.get("steps"), "location_name": a.get("location_name"), "is_pr": bool(a.get("is_pr")),
        "note": (notes or {}).get(a["activity_id"]),
        **(route or NO_ROUTE),
    }


def personal_records(activities: list[dict[str, Any]]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    runs = [a for a in activities if a["sport"] == "Run" and a.get("distance_meters")]
    if runs:
        longest = max(runs, key=lambda a: a["distance_meters"])
        records.append({"id": "longest_run", "title": "Longest run", "value": round(longest["distance_meters"] / 1000, 2),
                        "unit": "km", "date": longest["start_date"], "activity_id": longest["activity_id"]})
        paced = [a for a in runs if a["distance_meters"] >= 5000 and a.get("duration_seconds")]
        if paced:
            fastest = min(paced, key=lambda a: a["duration_seconds"] / a["distance_meters"])
            records.append({"id": "fastest_pace", "title": "Fastest pace (5 km+)",
                            "value": round(fastest["duration_seconds"] / (fastest["distance_meters"] / 1000)),
                            "unit": "sec/km", "date": fastest["start_date"], "activity_id": fastest["activity_id"]})
    timed = [a for a in activities if a.get("duration_seconds")]
    if timed:
        longest = max(timed, key=lambda a: a["duration_seconds"])
        records.append({"id": "longest_session", "title": f"Longest session ({longest['sport']})",
                        "value": round(longest["duration_seconds"]), "unit": "sec",
                        "date": longest["start_date"], "activity_id": longest["activity_id"]})
    climbs = [a for a in activities if a.get("elevation_gain_m")]
    if climbs:
        top = max(climbs, key=lambda a: a["elevation_gain_m"])
        records.append({"id": "most_climbing", "title": "Most climbing", "value": round(top["elevation_gain_m"]),
                        "unit": "m", "date": top["start_date"], "activity_id": top["activity_id"]})
    loaded = [a for a in activities if a.get("training_load")]
    if loaded:
        top = max(loaded, key=lambda a: a["training_load"])
        records.append({"id": "biggest_load", "title": "Biggest training load", "value": round(top["training_load"]),
                        "unit": "", "date": top["start_date"], "activity_id": top["activity_id"]})
    return records


def training_view(activities: list[dict[str, Any]], daily: list[dict[str, Any]], results: list[dict[str, Any]],
                  preferences: dict[str, Any], *, days: int, sport: str | None, today: date) -> dict[str, Any]:
    start = today - timedelta(days=days - 1)
    model = load_model(activities, daily)
    scoped = [a for a in activities if not sport or a["sport"].lower() == sport.lower()]
    window = [a for a in scoped if start.isoformat() <= a["start_date"] <= today.isoformat()]

    weekly: dict[str, dict[str, Any]] = {}
    for d in days_between(week_start(start), today):
        if d.weekday() == 0:
            weekly[iso(d)] = {"week": iso(d), "hours": 0.0, "km": 0.0, "load": 0.0, "sessions": 0, "by_sport": {}}
    sports: dict[str, dict[str, float]] = {}
    zone_total = [0.0] * ZONES
    zone_by_sport: dict[str, list[float]] = defaultdict(lambda: [0.0] * ZONES)
    for a in window:
        hours = (a.get("duration_seconds") or 0) / 3600
        km = (a.get("distance_meters") or 0) / 1000
        load = activity_load(a, model)[0]
        week = weekly[iso(week_start(parse(a["start_date"])))]
        week["hours"] += hours
        week["km"] += km
        week["load"] += load
        week["sessions"] += 1
        bucket = week["by_sport"].setdefault(a["sport"], {"hours": 0.0, "km": 0.0, "load": 0.0})
        bucket["hours"] += hours
        bucket["km"] += km
        bucket["load"] += load
        total = sports.setdefault(a["sport"], {"sessions": 0, "hours": 0.0, "km": 0.0, "load": 0.0})
        total["sessions"] += 1
        total["hours"] += hours
        total["km"] += km
        total["load"] += load
        for n, seconds in enumerate(zones_of(a)):
            zone_total[n] += seconds
            zone_by_sport[a["sport"]][n] += seconds

    def rounded(item: dict[str, Any]) -> dict[str, Any]:
        return {k: (round(v, 2) if isinstance(v, float) else v) for k, v in item.items()}

    weekly_rows = [
        {**rounded({k: v for k, v in w.items() if k != "by_sport"}), "by_sport": {s: rounded(v) for s, v in w["by_sport"].items()}}
        for w in weekly.values()
    ]
    total_hours = sum(s["hours"] for s in sports.values())
    weeks = max(1, len(weekly_rows))
    return {
        "period_days": days,
        "sport": sport,
        "kpis": {
            "sessions": len(window),
            "hours": round(total_hours, 1),
            "run_km": round(sum((a.get("distance_meters") or 0) for a in window if a["sport"] == "Run") / 1000, 1),
            "avg_weekly_load": round(sum(w["load"] for w in weekly.values()) / weeks),
            "active_days": len({a["start_date"] for a in window}),
        },
        "weekly": weekly_rows,
        "load": load_series(scoped, start, today, model),
        "zones": {"total_s": [round(z) for z in zone_total],
                  "by_sport": {s: [round(z) for z in v] for s, v in zone_by_sport.items()}},
        "sports": [{"sport": k, **rounded(v)} for k, v in sorted(sports.items(), key=lambda x: -x[1]["hours"])],
        "te_labels": [{"label": label, "count": count} for label, count in
                      Counter(a["te_label"] for a in window if a.get("te_label")).most_common()],
        "vo2max": [{"date": m["metric_date"], "value": m["vo2max"]} for m in daily
                   if m.get("vo2max") and m["metric_date"] >= (today - timedelta(days=max(days, 180))).isoformat()],
        "records": personal_records(scoped),
        "pr_count": sum(1 for a in window if a.get("is_pr")),
        "forecast": run_forecast(activities, results, preferences.get("garmin_10k_minutes"), today,
                                 vo2max=next((m["vo2max"] for m in sorted(daily, key=lambda m: m["metric_date"], reverse=True) if m.get("vo2max")), None)),
        "load_method": {
            "garmin_share": round(sum(1 for a in window if a.get("training_load") is not None) / len(window), 2) if window else None,
            "rest_hr": model.rest_hr, "max_hr": model.max_hr,
            "calibration": {k: round(v, 2) for k, v in model.factors.items()},
            "methodology": method("training_load"),
        },
    }

