"""Turn Garmin Personal API payloads into flat, typed rows.

Daily wellness rows are stored as namespaced raw JSON::

    {"_v": 2, "summary": {...}, "sleep": {...}, "hrv": {...}, "body_battery": {...}, "vo2max": {...}}

Databases created by v0.1 hold a single flat dict per day (every endpoint merged
with ``dict.update``). Those are kept under ``"_legacy"`` once a newer sync adds
namespaced sources, and every lookup falls back to them.
"""
from __future__ import annotations

import math
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

# Bump whenever the derived columns change so stored rows are reprocessed from raw JSON.
NORMALIZER_VERSION = 3

RAW_VERSION = 2
DAILY_SOURCES = ("summary", "sleep", "hrv", "body_battery", "vo2max")

SPORT_MAP = {
    "running": "Run", "run": "Run", "trail_running": "Run", "treadmill_running": "Run", "track_running": "Run",
    "badminton": "Badminton", "soccer": "Football", "football": "Football", "indoor_soccer": "Football",
    "cycling": "Ride", "road_biking": "Ride", "indoor_cycling": "Ride", "mountain_biking": "Ride",
    "walking": "Walk", "casual_walking": "Walk", "speed_walking": "Walk", "hiking": "Hike",
    "strength_training": "Strength", "cardio": "Cardio", "hiit": "Cardio", "indoor_cardio": "Cardio",
    "tennis": "Racquet", "pickleball": "Racquet", "padel": "Racquet", "squash": "Racquet",
    "lap_swimming": "Swim", "open_water_swimming": "Swim", "swimming": "Swim", "yoga": "Yoga",
}

# Personal identifiers that are never needed for analytics and are dropped at ingest.
_PRIVATE_KEYS = {"userProfilePK", "userProfilePk", "userProfileId", "ownerId", "deviceId", "userId"}
_PRIVATE_PREFIXES = ("owner", "userProfileImage", "profileImage")


def first(mapping: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = mapping.get(key)
        if value is not None and value != "":
            return value
    return None


def dig(obj: Any, path: str) -> Any:
    """Follow a dotted path through nested dicts; ``None`` when any hop is missing."""
    current = obj
    for part in path.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current


def pick(obj: Any, *paths: str) -> Any:
    """First non-empty value among dotted ``paths``."""
    for path in paths:
        value = dig(obj, path)
        if value is not None and value != "":
            return value
    return None


def num(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def whole(value: Any) -> int | None:
    number = num(value)
    return int(round(number)) if number is not None else None


def scrub(value: Any) -> Any:
    """Recursively drop owner/profile identifiers from a raw payload."""
    if isinstance(value, dict):
        return {
            key: scrub(item) for key, item in value.items()
            if key not in _PRIVATE_KEYS and not key.startswith(_PRIVATE_PREFIXES)
        }
    if isinstance(value, list):
        return [scrub(item) for item in value]
    return value


def activity_type(row: dict[str, Any]) -> str:
    raw = row.get("activityType") or row.get("sport") or row.get("type") or "Other"
    if isinstance(raw, dict):
        raw = raw.get("typeKey") or raw.get("typeName") or raw.get("sport") or "Other"
    key = str(raw).strip().lower().replace(" ", "_").replace("-", "_")
    return SPORT_MAP.get(key, "Other" if key in ("", "unknown", "other") else key.replace("_", " ").title())


def _time_of_day(value: Any) -> str | None:
    text = str(value or "")
    # "2026-10-25 07:04:11" or "2026-10-25T07:04:11.0"
    if len(text) >= 16 and text[10] in (" ", "T"):
        return text[11:16]
    return None


def normalize_activity(row: dict[str, Any]) -> dict[str, Any] | None:
    activity_id = first(row, "activityId", "activity_id", "id")
    start = first(row, "startTimeLocal", "startTimeGMT", "startDate", "start_time", "date")
    if activity_id is None or not start:
        return None
    sport = activity_type(row)
    te_label = first(row, "trainingEffectLabel")
    return {
        "activity_id": str(activity_id),
        "start_date": str(start)[:10],
        "start_time_local": _time_of_day(first(row, "startTimeLocal")),
        "sport": sport,
        "name": str(first(row, "activityName", "name", "title") or sport),
        "duration_seconds": num(first(row, "duration", "movingDuration", "elapsedDuration", "duration_seconds")),
        "distance_meters": num(first(row, "distance", "distanceMeters", "distance_meters")),
        "average_hr": num(first(row, "averageHR", "avgHR", "averageHeartRate", "average_hr")),
        "max_hr": num(first(row, "maxHR", "maxHeartRate", "max_hr")),
        "average_speed": num(first(row, "averageSpeed", "avgSpeed", "average_speed")),
        "max_speed": num(first(row, "maxSpeed")),
        "calories": num(first(row, "calories", "totalCalories")),
        "training_effect": num(first(row, "aerobicTrainingEffect", "trainingEffect", "training_effect")),
        "anaerobic_te": num(first(row, "anaerobicTrainingEffect")),
        "te_label": str(te_label).upper() if te_label and str(te_label).upper() not in ("UNKNOWN", "NONE") else None,
        "training_load": num(first(row, "activityTrainingLoad")),
        **{f"hr_zone_{n}_s": num(row.get(f"hrTimeInZone_{n}")) for n in range(1, 6)},
        "steps": whole(first(row, "steps")),
        "cadence_spm": num(first(row, "averageRunningCadenceInStepsPerMinute", "averageBikingCadenceInRevPerMinute")),
        "stride_cm": num(first(row, "avgStrideLength")),
        "elevation_gain_m": num(first(row, "elevationGain")),
        "location_name": first(row, "locationName"),
        "is_pr": 1 if row.get("isPR") or row.get("pr") else 0,
        "moderate_min": num(first(row, "moderateIntensityMinutes")),
        "vigorous_min": num(first(row, "vigorousIntensityMinutes")),
        "raw": scrub(row),
    }


def is_namespaced(raw: dict[str, Any]) -> bool:
    return isinstance(raw, dict) and raw.get("_v") == RAW_VERSION


def _sections(raw: dict[str, Any], name: str) -> list[Any]:
    """Candidate dicts for a source: the namespaced section, then any legacy flat payload."""
    if not is_namespaced(raw):
        return [raw]
    return [raw.get(name), raw.get("_legacy")]


def _get(raw: dict[str, Any], *candidates: tuple[str, str]) -> Any:
    for source, path in candidates:
        for section in _sections(raw, source):
            value = dig(section, path)
            if value is not None and value != "":
                return value
    return None


def _num(raw: dict[str, Any], *candidates: tuple[str, str]) -> float | None:
    """Like ``_get`` but skips non-numeric values (Garmin reuses keys such as ``stress`` for dicts)."""
    for source, path in candidates:
        for section in _sections(raw, source):
            value = num(dig(section, path))
            if value is not None:
                return value
    return None


def _label(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip() or value.upper() in ("NONE", "UNKNOWN", "NO_STATUS"):
        return None
    return value.upper()


def sleep_clock(raw: dict[str, Any], field: str) -> str | None:
    """Garmin's *TimestampLocal sleep fields are epoch ms of local wall-clock time; return "HH:MM"."""
    sleep = raw.get("sleep") if isinstance(raw.get("sleep"), dict) else None
    value = (sleep or {}).get(field)
    if value is None and sleep and isinstance(sleep.get("dailySleepDTO"), dict):
        value = sleep["dailySleepDTO"].get(field)
    if not isinstance(value, (int, float)) or value <= 0:
        return None
    return datetime.fromtimestamp(value / 1000, UTC).strftime("%H:%M")


def normalize_daily(raw: dict[str, Any], day: str) -> dict[str, Any]:
    """Derive every daily_metrics column from a (namespaced or legacy) raw payload."""
    bb_high = _num(raw, ("summary", "bodyBattery.maxValue"), ("body_battery", "bodyBatteryHighestValue"))
    return {
        "metric_date": day,
        "sleep_seconds": _num(raw, ("sleep", "sleepTimeSeconds"), ("sleep", "dailySleepDTO.sleepTimeSeconds")),
        "sleep_score": _num(raw, ("sleep", "sleepScores.overall.value"), ("sleep", "dailySleepDTO.sleepScores.overall.value"),
                            ("sleep", "overallSleepScore"), ("sleep", "sleepScore")),
        "sleep_qualifier": _label(_get(raw, ("sleep", "sleepScores.overall.qualifierKey"))),
        "sleep_need_min": _num(raw, ("sleep", "sleepNeed.actual")),
        "deep_s": _num(raw, ("sleep", "deepSleepSeconds")),
        "light_s": _num(raw, ("sleep", "lightSleepSeconds")),
        "rem_s": _num(raw, ("sleep", "remSleepSeconds")),
        "awake_s": _num(raw, ("sleep", "awakeSleepSeconds")),
        "sleep_start_local": sleep_clock(raw, "sleepStartTimestampLocal"),
        "sleep_end_local": sleep_clock(raw, "sleepEndTimestampLocal"),
        # Nightly value only: the weekly average is a different measure and must not stand in for it.
        "hrv_ms": _num(raw, ("hrv", "lastNightAvg"), ("hrv", "lastNightAverage")),
        "hrv_weekly_avg": _num(raw, ("hrv", "weeklyAvg")),
        "hrv_balanced_low": _num(raw, ("hrv", "baseline.balancedLow")),
        "hrv_balanced_high": _num(raw, ("hrv", "baseline.balancedUpper")),
        "hrv_status": _label(_get(raw, ("hrv", "status"))),
        "resting_hr": _num(raw, ("summary", "heartRate.restingValue"), ("summary", "restingHeartRate"), ("summary", "restingHR")),
        "stress": _num(raw, ("summary", "stress.avgLevel"), ("summary", "averageStressLevel"), ("summary", "avgStressLevel")),
        "stress_qualifier": _label(_get(raw, ("summary", "stress.qualifier"))),
        "body_battery": bb_high,
        "bb_high": bb_high,
        "bb_low": _num(raw, ("summary", "bodyBattery.minValue"), ("body_battery", "bodyBatteryLowestValue")),
        "bb_charged": _num(raw, ("summary", "bodyBattery.chargedValue"), ("body_battery", "charged")),
        "bb_drained": _num(raw, ("summary", "bodyBattery.drainedValue"), ("body_battery", "drained")),
        "intensity_moderate": _num(raw, ("summary", "intensityMinutes.moderate"), ("summary", "moderateIntensityMinutes")),
        "intensity_vigorous": _num(raw, ("summary", "intensityMinutes.vigorous"), ("summary", "vigorousIntensityMinutes")),
        "intensity_goal": _num(raw, ("summary", "intensityMinutes.goal"), ("summary", "intensityMinutesGoal")),
        "calories_active": _num(raw, ("summary", "calories.burnedActive"), ("summary", "activeKilocalories")),
        "calories_total": _num(raw, ("summary", "calories.burnedTotal"), ("summary", "totalKilocalories")),
        "floors_up": _num(raw, ("summary", "movement.floorsAscended.value"), ("summary", "floorsAscended")),
        "floors_goal": _num(raw, ("summary", "movement.floorsAscended.goal"), ("summary", "userFloorsAscendedGoal")),
        "respiration_avg": _num(raw, ("summary", "respiration.avgValue"), ("sleep", "averageRespirationValue")),
        "spo2_avg": _num(raw, ("sleep", "averageSpO2Value"), ("summary", "pulseOx.avgValue")),
        "vo2max": _num(raw, ("vo2max", "generic.vo2MaxPreciseValue"), ("vo2max", "generic.vo2MaxValue"),
                       ("vo2max", "vo2MaxPreciseValue"), ("vo2max", "vo2MaxValue")),
    }


def step_day_from_daily(raw: dict[str, Any], day: str) -> dict[str, Any] | None:
    steps = whole(_get(raw, ("summary", "movement.steps.value"), ("summary", "totalSteps")))
    if steps is None:
        return None
    return {
        "step_date": day,
        "steps": steps,
        "step_goal": whole(_get(raw, ("summary", "movement.steps.goal"), ("summary", "dailyStepGoal"))),
        "distance_m": num(_get(raw, ("summary", "movement.steps.distanceInMeters"), ("summary", "totalDistanceMeters"))),
    }


def normalize_step_day(row: dict[str, Any]) -> dict[str, Any] | None:
    """Row from ``/usersummary-service/stats/steps/daily``."""
    day = first(row, "calendarDate", "date", "summaryDate")
    steps = whole(first(row, "totalSteps", "steps", "stepCount"))
    if not day or steps is None:
        return None
    return {
        "step_date": str(day)[:10],
        "steps": steps,
        "step_goal": whole(first(row, "stepGoal", "dailyStepGoal", "goal")),
        "distance_m": num(first(row, "totalDistance", "totalDistanceMeters", "distanceInMeters")),
    }


def row_date(row: dict[str, Any]) -> str | None:
    day = pick(row, "calendarDate", "date", "startDate", "summaryDate", "generic.calendarDate", "dailySleepDTO.calendarDate")
    return str(day)[:10] if day else None


def group_by_day(rows: Iterable[Any]) -> dict[str, dict[str, Any]]:
    """Index one endpoint's rows by calendar day (later rows for the same day win)."""
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        if isinstance(row, dict) and (day := row_date(row)):
            grouped.setdefault(day, {}).update(scrub(row))
    return grouped


def merge_sources(existing: dict[str, Any] | None, updates: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Merge freshly fetched per-source payloads into a stored raw document.

    Each fetched source replaces that source wholesale; sources not fetched this time
    are preserved, so a partial sync never loses previously stored data.
    """
    if existing and is_namespaced(existing):
        merged = dict(existing)
    else:
        merged = {"_v": RAW_VERSION}
        if existing:
            merged["_legacy"] = existing
    for source, payload in updates.items():
        if source in DAILY_SOURCES and payload:
            merged[source] = payload
    return merged
