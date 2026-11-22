"""Weather context for workouts: conditions per activity, a heat-adjusted pace and personal heat sensitivity.

Privacy: weather is looked up for the *home city* only (rounded to 2 decimals, about 1 km), from
Open-Meteo, and only when the person switches it on. Activity GPS is never used or stored.
"""
from __future__ import annotations

import random
import statistics
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from typing import Any

import requests

from . import methods

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY = "temperature_2m,relative_humidity_2m,dew_point_2m,apparent_temperature"
ARCHIVE_LAG_DAYS = 6  # the archive trails today by a few days; newer days come from the forecast API
CHUNK_DAYS = 90
TIMEOUT_S = 10

OUTDOOR_SPORTS = {"Run", "Ride", "Walk", "Hike", "Football"}
INDOOR_WORDS = ("treadmill", "indoor", "virtual", "trainer", "zwift", "gym")

# (T + Td in °F, penalty %) breakpoints, interpolated linearly. A widely used coaching chart
# (temperature plus dew point), not a validated physiological model: see docs/methodology/weather.md.
HEAT_TABLE = ((100, 0.0), (110, 0.5), (120, 1.0), (130, 2.0), (140, 3.0), (150, 4.5), (160, 6.0), (170, 8.0), (180, 10.0), (200, 15.0))

MIN_RUNS = 20
MIN_RUN_SECONDS = 20 * 60
BOOTSTRAP = 1000

Getter = Callable[..., Any]


class WeatherError(RuntimeError):
    pass


# --- fetching --------------------------------------------------------------------------------

def _chunks(start: date, end: date, size: int = CHUNK_DAYS) -> Iterable[tuple[date, date]]:
    cursor = start
    while cursor <= end:
        stop = min(end, cursor + timedelta(days=size - 1))
        yield cursor, stop
        cursor = stop + timedelta(days=1)


def _parse(payload: dict[str, Any]) -> list[dict[str, Any]]:
    hourly = payload.get("hourly") or {}
    times = hourly.get("time") or []
    rows = []
    for i, stamp in enumerate(times):  # "2026-11-10T06:00" in the requested timezone
        def at(key: str, i: int = i) -> float | None:
            values = hourly.get(key) or []
            return values[i] if i < len(values) else None

        rows.append({"obs_date": stamp[:10], "hour": int(stamp[11:13]), "temp_c": at("temperature_2m"),
                     "dew_point_c": at("dew_point_2m"), "rh": at("relative_humidity_2m"), "apparent_c": at("apparent_temperature")})
    return [r for r in rows if r["temp_c"] is not None]


def fetch(lat: float, lon: float, start: date, end: date, *, today: date, timezone: str = "auto", get: Getter = requests.get) -> list[dict[str, Any]]:
    """Hourly weather for [start, end] at a rounded location. Raises WeatherError on network or API failures."""
    lat, lon = round(lat, 2), round(lon, 2)
    archive_end = today - timedelta(days=ARCHIVE_LAG_DAYS)
    spans: list[tuple[str, date, date]] = []
    if start <= archive_end:
        spans.append((ARCHIVE_URL, start, min(end, archive_end)))
    if end > archive_end:
        spans.append((FORECAST_URL, max(start, archive_end + timedelta(days=1)), end))
    rows: list[dict[str, Any]] = []
    for url, lo, hi in spans:
        for a, b in _chunks(lo, hi):
            params = {"latitude": lat, "longitude": lon, "start_date": a.isoformat(), "end_date": b.isoformat(),
                      "hourly": HOURLY, "timezone": timezone or "auto"}
            try:
                response = get(url, params=params, timeout=TIMEOUT_S, headers={"User-Agent": "garmin-signal"})
                response.raise_for_status()
                rows.extend(_parse(response.json()))
            except (requests.RequestException, ValueError) as exc:
                raise WeatherError(f"Open-Meteo request failed: {type(exc).__name__}") from exc
    return rows


# --- per activity ----------------------------------------------------------------------------

def is_outdoor(activity: dict[str, Any]) -> bool:
    name = (activity.get("name") or "").lower()
    return activity.get("sport") in OUTDOOR_SPORTS and not any(word in name for word in INDOOR_WORDS)


def index_hourly(rows: Iterable[dict[str, Any]]) -> dict[str, dict[int, dict[str, Any]]]:
    out: dict[str, dict[int, dict[str, Any]]] = {}
    for row in rows:
        out.setdefault(row["obs_date"], {})[int(row["hour"])] = row
    return out


def activity_conditions(activity: dict[str, Any], hourly: dict[str, dict[int, dict[str, Any]]]) -> dict[str, float] | None:
    """Mean conditions over the hours the activity covered, or None (indoor, or no weather for that time)."""
    if not is_outdoor(activity) or not activity.get("start_time_local"):
        return None
    day = hourly.get(activity["start_date"])
    if not day:
        return None
    start_h = int(activity["start_time_local"][:2])
    minutes = int(activity["start_time_local"][3:5]) + (activity.get("duration_seconds") or 0) / 60
    end_h = min(23, start_h + int(minutes // 60))
    hours = [day[h] for h in range(start_h, end_h + 1) if h in day]
    if not hours:
        return None

    def mean(key: str) -> float | None:
        values = [h[key] for h in hours if h.get(key) is not None]
        return round(statistics.fmean(values), 1) if values else None

    return {"temp_c": mean("temp_c"), "dew_point_c": mean("dew_point_c"), "rh": mean("rh"), "apparent_c": mean("apparent_c")}


def heat_penalty_pct(temp_c: float | None, dew_point_c: float | None) -> float | None:
    """Expected slowdown (%) from heat and humidity: the temperature + dew point (°F) coaching chart."""
    if temp_c is None or dew_point_c is None:
        return None
    total = (temp_c * 9 / 5 + 32) + (dew_point_c * 9 / 5 + 32)
    if total <= HEAT_TABLE[0][0]:
        return 0.0
    for (x0, y0), (x1, y1) in zip(HEAT_TABLE, HEAT_TABLE[1:], strict=False):
        if total <= x1:
            return round(y0 + (y1 - y0) * (total - x0) / (x1 - x0), 1)
    return HEAT_TABLE[-1][1]


def pace_s_per_km(activity: dict[str, Any]) -> float | None:
    speed = activity.get("average_speed")
    return round(1000 / speed) if speed else None


# --- personal heat sensitivity ---------------------------------------------------------------

def _ols(x: list[list[float]], y: list[float]) -> list[float] | None:
    """Least squares for a small design matrix via the normal equations (Gaussian elimination)."""
    k = len(x[0])
    a = [[sum(r[i] * r[j] for r in x) for j in range(k)] + [sum(r[i] * yi for r, yi in zip(x, y, strict=True))] for i in range(k)]
    for col in range(k):
        pivot = max(range(col, k), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-12:
            return None
        a[col], a[pivot] = a[pivot], a[col]
        for r in range(k):
            if r != col:
                f = a[r][col] / a[col][col]
                a[r] = [v - f * p for v, p in zip(a[r], a[col], strict=True)]
    return [a[i][k] / a[i][i] for i in range(k)]


def run_points(activities: Iterable[dict[str, Any]], hourly: dict[str, dict[int, dict[str, Any]]]) -> list[dict[str, Any]]:
    """Outdoor runs long enough to judge, with efficiency factor (metres per minute per beat) and conditions."""
    points = []
    for a in activities:
        if a.get("sport") != "Run" or (a.get("duration_seconds") or 0) < MIN_RUN_SECONDS:
            continue
        if not a.get("average_speed") or not a.get("average_hr"):
            continue
        conditions = activity_conditions(a, hourly)
        if not conditions or conditions["dew_point_c"] is None:
            continue
        points.append({"date": a["start_date"], "ef": round(a["average_speed"] * 60 / a["average_hr"], 4),
                       "dew_point_c": conditions["dew_point_c"], "temp_c": conditions["temp_c"]})
    return sorted(points, key=lambda p: p["date"])


def heat_sensitivity(points: list[dict[str, Any]], seed: int = 7) -> dict[str, Any]:
    """EF ~ a + b·dew point + c·days (fitness drift). Reports the % change in EF per +5 °C dew point with a 95% bootstrap CI.

    Only says "estimated" when there are enough runs and the interval excludes zero.
    """
    n = len(points)
    base: dict[str, Any] = {"n": n, "min_runs": MIN_RUNS, "methodology": methods.method("heat_sensitivity")}
    if n < MIN_RUNS:
        return {**base, "status": "not_enough_evidence", "reason": f"Needs {MIN_RUNS} outdoor runs with weather; has {n}."}
    first = date.fromisoformat(points[0]["date"])

    def fit(sample: list[dict[str, Any]]) -> float | None:
        x = [[1.0, p["dew_point_c"], (date.fromisoformat(p["date"]) - first).days] for p in sample]
        beta = _ols(x, [p["ef"] for p in sample])
        mean_ef = statistics.fmean(p["ef"] for p in sample)
        return None if beta is None or not mean_ef else 100 * 5 * beta[1] / mean_ef

    estimate = fit(points)
    if estimate is None:
        return {**base, "status": "not_enough_evidence", "reason": "Dew point barely varies across your runs."}
    rng = random.Random(seed)
    draws = sorted(d for _ in range(BOOTSTRAP) if (d := fit([points[rng.randrange(n)] for _ in range(n)])) is not None)
    lo, hi = draws[int(0.025 * len(draws))], draws[int(0.975 * len(draws)) - 1]
    dews = [p["dew_point_c"] for p in points]
    out = {**base, "effect_pct_per_5c": round(estimate, 1), "ci95": [round(lo, 1), round(hi, 1)],
           "dew_point_range_c": [round(min(dews), 1), round(max(dews), 1)]}
    if lo <= 0 <= hi:
        return {**out, "status": "not_enough_evidence", "reason": "The 95% interval includes no effect."}
    return {**out, "status": "estimated"}


def activities_view(activities: list[dict[str, Any]], weather_rows: list[dict[str, Any]], *, days: int, today: date,
                    enabled: bool, has_home: bool) -> dict[str, Any]:
    hourly = index_hourly(weather_rows)
    cutoff = (today - timedelta(days=days - 1)).isoformat()
    items = []
    for a in sorted(activities, key=lambda a: (a["start_date"], a.get("start_time_local") or ""), reverse=True):
        if a["start_date"] < cutoff or not is_outdoor(a):
            continue
        conditions = activity_conditions(a, hourly)
        pace = pace_s_per_km(a) if a.get("distance_meters") else None
        penalty = heat_penalty_pct(conditions["temp_c"], conditions["dew_point_c"]) if conditions else None
        items.append({
            "activity_id": a["activity_id"], "start_date": a["start_date"], "sport": a["sport"], "name": a["name"],
            "pace_s_per_km": pace, "conditions": conditions, "heat_penalty_pct": penalty,
            "adjusted_pace_s_per_km": round(pace / (1 + penalty / 100)) if pace and penalty else pace,
        })
    points = run_points(activities, hourly)
    return {"enabled": enabled, "has_home": has_home, "activities": items, "points": points[-120:],
            "sensitivity": heat_sensitivity(points), "methodology": {"heat_adjustment": methods.method("heat_adjustment")}}
