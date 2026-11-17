"""Training analytics: volume, load, acute:chronic ratio, zones and records."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import median
from typing import Any

from .common import days_between, iso, parse, week_start
from .forecast import run_forecast

ZONES = 5
DEFAULT_PROXY_FACTOR = 2.5
MIN_CALIBRATION_ACTIVITIES = 5
ACWR_MIN_HISTORY_DAYS = 28

ACWR_BANDS = (
    (0.8, "low", "Below your usual"),
    (1.3, "optimal", "In your usual range"),
    (1.5, "building", "Building fast"),
    (float("inf"), "spike", "Spike"),
)


def hr_proxy(activity: dict[str, Any]) -> float | None:
    """Transparent duration × HR-above-rest proxy for activities without Garmin load."""
    if not activity.get("average_hr") or not activity.get("duration_seconds"):
        return None
    return activity["duration_seconds"] / 60 * max(activity["average_hr"] - 60, 0) / 100


def proxy_factor(activities: list[dict[str, Any]]) -> float:
    """Scale the proxy onto Garmin's load scale using activities that have both."""
    ratios = [a["training_load"] / p for a in activities
              if a.get("training_load") and (p := hr_proxy(a))]
    return median(ratios) if len(ratios) >= MIN_CALIBRATION_ACTIVITIES else DEFAULT_PROXY_FACTOR


def activity_load(activity: dict[str, Any], factor: float) -> tuple[float, str]:
    if activity.get("training_load") is not None:
        return float(activity["training_load"]), "garmin"
    proxy = hr_proxy(activity)
    return (proxy * factor, "estimated") if proxy is not None else (0.0, "none")


def zones_of(activity: dict[str, Any]) -> list[float]:
    return [float(activity.get(f"hr_zone_{n}_s") or 0) for n in range(1, ZONES + 1)]


def acwr_band(ratio: float) -> tuple[str, str]:
    for upper, key, label in ACWR_BANDS:
        if ratio < upper:
            return key, label
    return ACWR_BANDS[-1][1], ACWR_BANDS[-1][2]


def load_series(activities: list[dict[str, Any]], start: date, end: date, factor: float) -> dict[str, Any]:
    """Daily load with rolling 7-day acute and 28-day chronic (weekly-equivalent) values."""
    per_day: dict[str, float] = defaultdict(float)
    for a in activities:
        per_day[a["start_date"]] += activity_load(a, factor)[0]
    history_start = start - timedelta(days=27)
    window = list(days_between(history_start, end))
    values = [per_day.get(iso(d), 0.0) for d in window]
    daily, acute_series, chronic_series = [], [], []
    for i, day in enumerate(window):
        if day < start:
            continue
        acute = sum(values[max(0, i - 6): i + 1])
        chronic = sum(values[max(0, i - 27): i + 1]) / 4
        daily.append({"date": iso(day), "load": round(values[i], 1)})
        acute_series.append({"date": iso(day), "value": round(acute, 1)})
        chronic_series.append({"date": iso(day), "value": round(chronic, 1)})
    first_activity = min((a["start_date"] for a in activities), default=None)
    history_days = (end - parse(first_activity)).days + 1 if first_activity else 0
    acute_now = acute_series[-1]["value"] if acute_series else 0
    chronic_now = chronic_series[-1]["value"] if chronic_series else 0
    available = history_days >= ACWR_MIN_HISTORY_DAYS and chronic_now > 0
    ratio = round(acute_now / chronic_now, 2) if available else None
    band, label = acwr_band(ratio) if ratio is not None else (None, f"Needs {ACWR_MIN_HISTORY_DAYS} days of history")
    return {
        "daily": daily, "acute": acute_series, "chronic": chronic_series,
        "acwr": {"ratio": ratio, "band": band, "label": label, "available": available,
                 "acute": acute_now, "chronic": chronic_now},
    }


def activity_summary(a: dict[str, Any], factor: float, notes: dict[str, Any] | None = None) -> dict[str, Any]:
    load, source = activity_load(a, factor)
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
    factor = proxy_factor(activities)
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
        load = activity_load(a, factor)[0]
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
        "load": load_series(scoped, start, today, factor),
        "zones": {"total_s": [round(z) for z in zone_total],
                  "by_sport": {s: [round(z) for z in v] for s, v in zone_by_sport.items()}},
        "sports": [{"sport": k, **rounded(v)} for k, v in sorted(sports.items(), key=lambda x: -x[1]["hours"])],
        "te_labels": [{"label": label, "count": count} for label, count in
                      Counter(a["te_label"] for a in window if a.get("te_label")).most_common()],
        "vo2max": [{"date": m["metric_date"], "value": m["vo2max"]} for m in daily
                   if m.get("vo2max") and m["metric_date"] >= (today - timedelta(days=max(days, 180))).isoformat()],
        "records": personal_records(scoped),
        "pr_count": sum(1 for a in window if a.get("is_pr")),
        "forecast": run_forecast(activities, results, preferences.get("garmin_10k_minutes"), today),
        "load_method": {
            "garmin_share": round(sum(1 for a in window if a.get("training_load") is not None) / len(window), 2) if window else None,
            "proxy_factor": round(factor, 2),
        },
    }

