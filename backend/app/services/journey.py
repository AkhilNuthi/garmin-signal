"""The Expedition: lifetime steps as a journey around the Earth.

Progress is measured in steps (50M steps ≈ one lap of the Earth at a typical
stride). Real distance comes from Garmin's per-day step distance where available,
otherwise from the athlete's own median stride.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from . import geo
from .common import downsample, mean, median_or_none, parse
from .methods import method

EARTH_CIRCUMFERENCE_M = 40_075_017  # WGS 84 equatorial circumference, 2πa with a = 6,378,137 m
EARTH_STEPS = 50_000_000
EVEREST_M = 8_848.86  # 2020 joint China–Nepal survey
FLOOR_HEIGHT_M = 3.0  # Garmin counts one floor per ~3 m (10 ft) of barometric climb
DEFAULT_STRIDE_M = 0.75  # walking step length used only until 7 days of measured stride exist
# Steps/day at which all-cause mortality benefit levels off (Paluch et al. 2022 meta-analysis).
PALUCH_PLATEAU = {"under_60": (8_000, 10_000), "60_plus": (6_000, 8_000)}
MIN_STRIDE_SAMPLES = 7
PACE_WINDOW_DAYS = 30
SERIES_POINTS = 120

STEP_MILESTONES = (
    {"id": "first_million", "steps": 1_000_000, "name": "First million", "icon": "footprints"},
    {"id": "city_explorer", "steps": 5_000_000, "name": "City explorer", "icon": "building"},
    {"id": "continental_traveller", "steps": 10_000_000, "name": "Continental traveller", "icon": "map"},
    {"id": "halfway_legend", "steps": 25_000_000, "name": "Halfway legend", "icon": "flag"},
    {"id": "around_the_world", "steps": 50_000_000, "name": "Around the world", "icon": "globe"},
)

# Distance landmarks for the "you've walked as far as…" comparisons (approximate where marked).
LANDMARKS = (
    {"name": "A marathon", "distance_m": 42_195, "approx": False},
    {"name": "Bengaluru → Mysuru", "distance_m": 145_000, "approx": True},
    {"name": "London → Paris", "distance_m": 344_000, "approx": True},
    {"name": "Bengaluru → Mumbai", "distance_m": 980_000, "approx": True},
    {"name": "Length of India", "distance_m": 3_214_000, "approx": True},
    {"name": "The Nile", "distance_m": 6_650_000, "approx": True},
    {"name": "The Great Wall", "distance_m": 21_196_000, "approx": True},
    {"name": "Around the Earth", "distance_m": EARTH_CIRCUMFERENCE_M, "approx": False},
    {"name": "To the Moon", "distance_m": 384_400_000, "approx": True},
)


def stride_m(step_days: list[dict[str, Any]], override_cm: float | None) -> tuple[float, str]:
    if override_cm:
        return override_cm / 100, "preference"
    samples = [d["distance_m"] / d["steps"] for d in step_days if d.get("distance_m") and d.get("steps")]
    if len(samples) >= MIN_STRIDE_SAMPLES:
        return median_or_none(samples) or DEFAULT_STRIDE_M, "measured"
    return DEFAULT_STRIDE_M, "default"


def _eta(remaining: float, pace_per_day: float | None, today: date) -> str | None:
    if not pace_per_day or pace_per_day <= 0 or remaining <= 0:
        return None
    return (today + timedelta(days=int(remaining / pace_per_day) + 1)).isoformat()


GEO_LEVELS = (("city", "Around {name}", "city boundary"), ("state", "Around {name}", "state boundary"),
              ("country", "Around {name}", "national boundary"))


def geo_milestones(home: dict[str, Any] | None) -> list[dict[str, Any]]:
    """City → state → country perimeters, then the Earth, ordered by distance."""
    items = []
    for level, title, detail in GEO_LEVELS:
        data = (home or {}).get("levels", {}).get(level)
        if data and data.get("perimeter_m"):
            items.append({"id": level, "name": title.format(name=data["name"]), "detail": detail, "distance_m": data["perimeter_m"]})
    if home:
        items.append({"id": "earth", "name": "Around the Earth", "detail": "WGS 84 equator", "distance_m": EARTH_CIRCUMFERENCE_M})
    return sorted(items, key=lambda m: m["distance_m"])


def landmarks_for(home: dict[str, Any] | None) -> tuple[dict[str, Any], ...]:
    if not home:
        return LANDMARKS
    local = geo.city_ladder(home["lat"], home["lon"], home["name"])
    return (LANDMARKS[0], *local, *LANDMARKS[-2:])  # a marathon, real cities from home, the Earth, the Moon


def journey_view(step_days: list[dict[str, Any]], daily: list[dict[str, Any]], preferences: dict[str, Any], *, today: date,
                 home: dict[str, Any] | None = None) -> dict[str, Any]:
    configured_start = preferences.get("journey_start_date")
    rows = sorted((d for d in step_days if d.get("steps") is not None and d["step_date"] <= today.isoformat()), key=lambda d: d["step_date"])
    start = configured_start or (rows[0]["step_date"] if rows else None)
    if start:
        rows = [d for d in rows if d["step_date"] >= start]
    stride, stride_source = stride_m(rows, preferences.get("stride_length_cm"))

    total_steps = 0
    total_m = 0.0
    measured_days = 0
    milestones = [{**m, "reached_on": None} for m in STEP_MILESTONES]
    landmarks = [{**lm, "reached_on": None} for lm in landmarks_for(home)]
    geo_steps = [{**m, "reached_on": None} for m in geo_milestones(home)]
    series: list[dict[str, Any]] = []
    best_day: dict[str, Any] | None = None
    for d in rows:
        total_steps += d["steps"]
        if d.get("distance_m"):
            total_m += d["distance_m"]
            measured_days += 1
        else:
            total_m += d["steps"] * stride
        for m in milestones:
            if m["reached_on"] is None and total_steps >= m["steps"]:
                m["reached_on"] = d["step_date"]
        for lm in (*landmarks, *geo_steps):
            if lm["reached_on"] is None and total_m >= lm["distance_m"]:
                lm["reached_on"] = d["step_date"]
        series.append({"date": d["step_date"], "steps": total_steps, "distance_m": round(total_m)})
        if best_day is None or d["steps"] > best_day["steps"]:
            best_day = {"date": d["step_date"], "steps": d["steps"]}

    pace_start = (today - timedelta(days=PACE_WINDOW_DAYS - 1)).isoformat()
    recent = [d for d in rows if d["step_date"] >= pace_start]
    steps_per_day = mean(d["steps"] for d in recent)
    meters_per_day = mean((d.get("distance_m") or d["steps"] * stride) for d in recent)

    next_milestone = next((m for m in milestones if m["reached_on"] is None), None)
    for m in milestones:
        m["remaining_steps"] = max(0, m["steps"] - total_steps)
        m["eta"] = _eta(m["remaining_steps"], steps_per_day, today) if m["reached_on"] is None else None
    next_landmark = next((lm for lm in landmarks if lm["reached_on"] is None), None)
    if next_landmark:
        next_landmark = {**next_landmark, "remaining_m": round(next_landmark["distance_m"] - total_m),
                         "eta": _eta(next_landmark["distance_m"] - total_m, meters_per_day, today)}

    for m in geo_steps:
        m["remaining_m"] = max(0, round(m["distance_m"] - total_m))
        m["times"] = round(total_m / m["distance_m"], 3)
        m["eta"] = _eta(m["remaining_m"], meters_per_day, today) if m["reached_on"] is None else None

    floor_rows = [m for m in daily if m.get("floors_up") is not None and (not start or m["metric_date"] >= start)]
    floors = sum(m["floors_up"] for m in floor_rows)
    climbed_m = floors * FLOOR_HEIGHT_M
    days_total = (today - parse(start)).days + 1 if start else 0

    return {
        "configured": bool(configured_start),
        "start_date": start,
        "coverage": {"days_with_data": len(rows), "days_total": days_total, "days_measured": measured_days,
                     "days_estimated": len(rows) - measured_days, "first_data_date": rows[0]["step_date"] if rows else None},
        "totals": {"steps": total_steps, "distance_m": round(total_m), "stride_m": round(stride, 3), "stride_source": stride_source},
        "earth": {"target_steps": EARTH_STEPS, "progress": round(total_steps / EARTH_STEPS, 5),
                  "circumference_m": EARTH_CIRCUMFERENCE_M, "laps": int(total_m // EARTH_CIRCUMFERENCE_M),
                  "lap_progress": round((total_m % EARTH_CIRCUMFERENCE_M) / EARTH_CIRCUMFERENCE_M, 5)},
        "milestones": milestones,
        "home": {"name": home["name"], "lat": home["lat"], "lon": home["lon"], "country_code": home.get("country_code"),
                 "levels": {k: v and {"name": v["name"], "perimeter_m": v["perimeter_m"]} for k, v in home["levels"].items()}}
        if home else None,
        "geo_milestones": geo_steps,
        "next_geo_milestone": next((m for m in geo_steps if m["reached_on"] is None), None),
        "next_milestone": next_milestone,
        "landmarks": [lm for lm in landmarks if lm["reached_on"]],
        "next_landmark": next_landmark,
        "pace": {"steps_per_day_30d": round(steps_per_day) if steps_per_day else None,
                 "meters_per_day_30d": round(meters_per_day) if meters_per_day else None},
        "everest": {"floors": round(floors), "meters": round(climbed_m), "everests": round(climbed_m / EVEREST_M, 3),
                    "progress": round((climbed_m % EVEREST_M) / EVEREST_M, 4), "days_with_floors": len(floor_rows)},
        "best_day": best_day,
        "fun_facts": _fun_facts(total_steps, total_m, climbed_m, rows) + _home_facts(geo_steps),
        "series": downsample(series, SERIES_POINTS),
        "methodology": method("expedition"),
    }


def _home_facts(geo_steps: list[dict[str, Any]]) -> list[dict[str, str]]:
    facts = []
    for m in geo_steps:
        if m["id"] == "earth" or not m["times"]:
            continue
        value = f"{m['times']:.1f}×" if m["times"] >= 1 else f"{m['times']:.0%}"
        facts.append({"label": f"{m['name']} ({m['distance_m'] / 1000:,.0f} km {m['detail']})", "value": value})
    return facts


def _fun_facts(steps: int, meters: float, climbed_m: float, rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    if not steps:
        return []
    facts = [
        {"label": "Marathons of walking", "value": f"{meters / 42_195:.1f}"},
        {"label": "Times up the Eiffel Tower", "value": f"{climbed_m / 330:.0f}"},
        {"label": "Average steps per day", "value": f"{steps / max(1, len(rows)):,.0f}"},
    ]
    goal_days = sum(1 for d in rows if d.get("step_goal") and d["steps"] >= d["step_goal"])
    if goal_days:
        facts.append({"label": "Days you hit your step goal", "value": f"{goal_days:,}"})
    low = PALUCH_PLATEAU["under_60"][0]
    in_band = sum(1 for d in rows if d["steps"] >= low)
    if rows:
        facts.append({"label": f"Days at {low:,}+ steps (Paluch 2022 benefit plateau)",
                      "value": f"{in_band / len(rows):.0%}"})
    return facts
