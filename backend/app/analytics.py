from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any


SPORT_MAP = {
    "running": "Run", "run": "Run", "trail_running": "Run", "treadmill_running": "Run",
    "badminton": "Badminton", "soccer": "Football", "football": "Football", "indoor_soccer": "Football",
    "cycling": "Ride", "road_biking": "Ride", "indoor_cycling": "Ride", "walking": "Walk", "hiking": "Hike",
    "strength_training": "Strength", "cardio": "Cardio", "tennis": "Racquet", "pickleball": "Racquet",
}


def first(mapping: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = mapping.get(key)
        if value is not None and value != "":
            return value
    return None


def activity_type(row: dict[str, Any]) -> str:
    raw = row.get("activityType") or row.get("sport") or row.get("type") or "Other"
    if isinstance(raw, dict):
        raw = raw.get("typeKey") or raw.get("typeName") or raw.get("sport") or "Other"
    key = str(raw).strip().lower().replace(" ", "_").replace("-", "_")
    return SPORT_MAP.get(key, "Other" if key in ("", "unknown", "other") else key.replace("_", " ").title())


def normalize_activity(row: dict[str, Any]) -> dict[str, Any] | None:
    activity_id = first(row, "activityId", "activity_id", "id")
    start = first(row, "startTimeLocal", "startTimeGMT", "startDate", "start_time", "date")
    if activity_id is None or not start:
        return None
    start_date = str(start)[:10]
    distance = first(row, "distance", "distanceMeters", "distance_meters")
    speed = first(row, "averageSpeed", "avgSpeed", "average_speed")
    duration = first(row, "duration", "movingDuration", "elapsedDuration", "duration_seconds")
    sport_raw = row.get("activityType") or row.get("sport") or row.get("type") or "Other"
    sport = activity_type(row)
    return {
        "activity_id": str(activity_id), "start_date": start_date,
        "sport": sport, "name": str(first(row, "activityName", "name", "title") or sport),
        "duration_seconds": _number(duration), "distance_meters": _number(distance),
        "average_hr": _number(first(row, "averageHR", "avgHR", "averageHeartRate", "average_hr")),
        "max_hr": _number(first(row, "maxHR", "maxHeartRate", "max_hr")),
        "average_speed": _number(speed), "calories": _number(first(row, "calories", "totalCalories")),
        "training_effect": _number(first(row, "aerobicTrainingEffect", "trainingEffect", "training_effect")),
        "raw": row,
    }


def normalize_metric(row: dict[str, Any]) -> dict[str, Any] | None:
    day = first(row, "calendarDate", "date", "startDate", "summaryDate")
    if not day:
        return None
    return {
        "metric_date": str(day)[:10],
        "sleep_seconds": _number(first(row, "sleepTimeSeconds", "sleepDurationSeconds", "sleepSeconds", "sleepTime")),
        "sleep_score": _number(first(row, "sleepScore", "overallSleepScore", "score")),
        "hrv_ms": _number(first(row, "lastNightAvg", "lastNightAverage", "weeklyAvg", "hrvValue", "hrv")),
        "resting_hr": _number(first(row, "restingHeartRate", "restingHR", "resting_hr")),
        "body_battery": _number(first(row, "charged", "bodyBatteryEndOfDay", "bodyBattery", "body_battery")),
        "stress": _number(first(row, "avgStressLevel", "averageStressLevel", "stressLevel", "stress")),
        "raw": row,
    }


def _number(value: Any) -> float | None:
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def dashboard_summary(activities: list[dict[str, Any]], metrics: list[dict[str, Any]], results: list[dict[str, Any]], days: int, garmin_10k: float | None) -> dict[str, Any]:
    cutoff = (date.today() - timedelta(days=days - 1)).isoformat()
    acts = [a for a in activities if a["start_date"] >= cutoff]
    daily = [m for m in metrics if m["metric_date"] >= cutoff]
    recent_start = date.today() - timedelta(days=6)
    previous_start = recent_start - timedelta(days=7)
    weekly: dict[str, dict[str, Any]] = {}
    sport_totals: dict[str, dict[str, float]] = {}
    for a in acts:
        d = date.fromisoformat(a["start_date"])
        week = (d - timedelta(days=d.weekday())).isoformat()
        item = weekly.setdefault(week, {"week": week, "activities": 0, "duration_hours": 0, "distance_km": 0})
        item["activities"] += 1
        item["duration_hours"] += (a.get("duration_seconds") or 0) / 3600
        item["distance_km"] += (a.get("distance_meters") or 0) / 1000
        total = sport_totals.setdefault(a["sport"], {"sessions": 0, "hours": 0, "hr_load": 0, "hr_minutes": 0})
        total["sessions"] += 1
        total["hours"] += (a.get("duration_seconds") or 0) / 3600
        if a.get("average_hr") and a.get("duration_seconds"):
            # Transparent HR-duration proxy. Not equivalent to external load or Garmin training load.
            load = a["duration_seconds"] / 60 * max(a["average_hr"] - 60, 0) / 100
            total["hr_load"] += load
            total["hr_minutes"] += a["duration_seconds"] / 60
    return {
        "period_days": days,
        "activity_count": len(acts),
        "run_distance_km": round(sum((a.get("distance_meters") or 0) for a in acts if a["sport"] == "Run") / 1000, 1),
        "training_hours": round(sum((a.get("duration_seconds") or 0) for a in acts) / 3600, 1),
        "weekly": sorted(weekly.values(), key=lambda x: x["week"]),
        "sports": [{"sport": k, **{key: round(value, 1) for key, value in v.items()}} for k, v in sorted(sport_totals.items(), key=lambda x: -x[1]["hours"])],
        "recovery": sorted(daily, key=lambda x: x["metric_date"]),
        "forecast": run_forecast(activities, results, garmin_10k),
        "observed_patterns": _observed_patterns(activities, metrics, recent_start, previous_start),
    }


def _observed_patterns(activities: list[dict[str, Any]], metrics: list[dict[str, Any]], recent_start: date, previous_start: date) -> list[dict[str, str]]:
    patterns = []
    current_end = recent_start + timedelta(days=7)
    previous_end = recent_start
    for label, key, suffix in (("Training time", "duration_seconds", "hours"),):
        current = [a.get(key) for a in activities if recent_start.isoformat() <= a["start_date"] < current_end.isoformat()]
        previous = [a.get(key) for a in activities if previous_start.isoformat() <= a["start_date"] < previous_end.isoformat()]
        cur = sum(v or 0 for v in current) / 3600
        prev = sum(v or 0 for v in previous) / 3600
        if cur or prev:
            patterns.append(_change_pattern(label, cur, prev, suffix))
    for label, key, suffix in (("Average HRV", "hrv_ms", "ms"), ("Average sleep", "sleep_seconds", "hours")):
        current = [m.get(key) for m in metrics if recent_start.isoformat() <= m["metric_date"] < current_end.isoformat() and m.get(key) is not None]
        previous = [m.get(key) for m in metrics if previous_start.isoformat() <= m["metric_date"] < previous_end.isoformat() and m.get(key) is not None]
        if current and previous:
            cur = sum(current) / len(current)
            prev = sum(previous) / len(previous)
            if key == "sleep_seconds":
                cur /= 3600
                prev /= 3600
            patterns.append(_change_pattern(label, cur, prev, suffix))
    return patterns


def _change_pattern(label: str, current: float, previous: float, suffix: str) -> dict[str, str]:
    delta = current - previous
    if abs(delta) < (0.15 if suffix == "hours" else 1.0):
        statement = f"{label} stayed close to the prior 7 days"
        detail = f"{current:.1f} {suffix} in the last 7 days vs {previous:.1f} {suffix} before"
    else:
        direction = "up" if delta > 0 else "down"
        statement = f"{label} {direction} {abs(delta):.1f} {suffix} vs the prior 7 days"
        detail = f"{current:.1f} {suffix} in the last 7 days vs {previous:.1f} {suffix} before"
    return {"title": statement, "detail": detail, "interpretation": "Observed change; this does not establish what caused it."}


def run_forecast(activities: list[dict[str, Any]], results: list[dict[str, Any]], garmin_10k: float | None) -> dict[str, Any]:
    today = date.today()
    recent_runs = [a for a in activities if a["sport"] == "Run" and a.get("distance_meters") and a["distance_meters"] >= 3000 and a.get("duration_seconds") and (today - date.fromisoformat(a["start_date"])).days <= 365]
    source = "race_results"
    evidence: list[dict[str, Any]] = []
    projections: list[float] = []
    for result in results:
        try:
            age = (today - date.fromisoformat(result["event_date"])).days
            distance, seconds = float(result["distance_meters"]), float(result["time_seconds"])
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= age <= 730 and distance >= 3000 and seconds > 0:
            projections.append(seconds * (10000 / distance) ** 1.06)
            evidence.append({"date": result["event_date"], "label": result.get("label", "Race / time trial"), "distance_km": round(distance / 1000, 2), "time_seconds": round(seconds), "source": "result"})
    if not projections and len(recent_runs) >= 5:
        source = "training_runs"
        for run in recent_runs:
            projections.append(run["duration_seconds"] * (10000 / run["distance_meters"]) ** 1.06)
            evidence.append({"date": run["start_date"], "label": run.get("name", "Run"), "distance_km": round(run["distance_meters"] / 1000, 2), "time_seconds": round(run["duration_seconds"]), "source": "training"})
        evidence = sorted(evidence, key=lambda x: x["time_seconds"])[:5]
        projections = [x["time_seconds"] * (10000 / (x["distance_km"] * 1000)) ** 1.06 for x in evidence]
    estimate = median(projections) if projections else None
    if estimate is None:
        confidence = "Not enough evidence"
        low = high = None
        explanation = "Add at least five recent runs of 3 km or longer, or log a race/time trial, to get a cautious projection."
    else:
        spread = (max(projections) - min(projections)) / estimate if len(projections) > 1 else 0.2
        confidence = "Moderate" if len(projections) >= 3 and spread <= 0.18 and source == "race_results" else "Low"
        uncertainty = max(0.06, min(0.2, spread / 2 + (0.04 if source == "training_runs" else 0.02)))
        low, high = estimate * (1 - uncertainty), estimate * (1 + uncertainty)
        explanation = ("Riegel distance scaling (exponent 1.06) applied to your logged race/time-trial results; the range reflects disagreement between results and is not a guarantee." if source == "race_results" else "Riegel distance scaling applied to recent run activities. Training runs may not be maximal efforts, so confidence is low; record a race or time trial for a better calibration.")
    return {
        "available": estimate is not None,
        "estimate_seconds": round(estimate) if estimate is not None else None,
        "low_seconds": round(low) if low is not None else None,
        "high_seconds": round(high) if high is not None else None,
        "garmin_seconds": round(garmin_10k * 60) if garmin_10k else None,
        "confidence": confidence,
        "method": source if estimate is not None else None,
        "evidence_count": len(projections),
        "evidence": evidence,
        "explanation": explanation,
    }
