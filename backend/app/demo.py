"""Deterministic synthetic athlete used by demo mode.

Generated relative to "today" with a fixed seed, so every visitor sees the same
story: a multisport runner ~700 days into their step expedition.
"""
from __future__ import annotations

import math
import random
import statistics
import zlib
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import lru_cache
from typing import Any

JOURNEY_DAYS = 700
WELLNESS_DAYS = 180
ACTIVITY_WEEKS = 26

# (weekday, sport, base seconds, base metres, avg HR, start time, TE label)
WEEKLY_PLAN = (
    (0, "Run", 2700, 7200, 146, "06:15", "BASE"),
    (1, "Badminton", 4200, None, 151, "19:30", "ANAEROBIC_CAPACITY"),
    (2, "Run", 2400, 6000, 158, "06:10", "TEMPO"),
    (3, "Walk", 3000, 3800, 104, "18:00", "RECOVERY"),
    (4, "Football", 5100, None, 149, "20:00", "VO2MAX"),
    (5, "Run", 4500, 12000, 143, "07:00", "BASE"),
)
JOURNAL_NOTES = (
    (2, 4, 4, "Legs felt springy on the tempo. Kept it controlled.", ["great sleep"]),
    (5, 3, 2, "Long day at work, skipped the cooldown.", ["work stress"]),
    (9, 5, 4, "Football was electric — scored twice!", ["race"]),
    (13, 3, 3, "Easy walk, calves still a bit sore.", ["sore"]),
    (16, 4, 5, "Long run along the lake. Perfect weather.", ["great sleep"]),
    (20, 2, 2, "Slept badly, took a rest day.", ["rest day"]),
    (24, 4, 4, "Badminton doubles, good rallies.", []),
)


@dataclass
class DemoDataset:
    activities: list[dict[str, Any]] = field(default_factory=list)
    daily: list[dict[str, Any]] = field(default_factory=list)
    step_days: list[dict[str, Any]] = field(default_factory=list)
    entries: list[dict[str, Any]] = field(default_factory=list)
    results: list[dict[str, Any]] = field(default_factory=list)
    preferences: dict[str, Any] = field(default_factory=dict)
    weather: list[dict[str, Any]] = field(default_factory=list)


def _zones(rng: random.Random, seconds: float, hr: float) -> dict[str, float]:
    intensity = max(0.0, min(1.0, (hr - 100) / 70))
    weights = [max(0.02, 1 - intensity * 1.6), 0.6 - intensity * 0.3, 0.3 + intensity * 0.2, intensity * 0.5, max(0.0, intensity - 0.6)]
    total = sum(weights)
    return {f"hr_zone_{n + 1}_s": round(seconds * w / total * rng.uniform(0.9, 1.1)) for n, w in enumerate(weights)}


def _activities(rng: random.Random, today: date) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for week in range(ACTIVITY_WEEKS):
        monday = today - timedelta(days=today.weekday() + 7 * week)
        progression = 1 + (ACTIVITY_WEEKS - week) * 0.006
        for weekday, sport, seconds, metres, hr, start, label in WEEKLY_PLAN:
            day = monday + timedelta(days=weekday)
            if day > today or rng.random() < 0.08:
                continue
            duration = max(1200.0, seconds * rng.uniform(0.85, 1.15))
            distance = metres * rng.uniform(0.9, 1.12) * (progression if sport == "Run" else 1) if metres else None
            avg_hr = hr + rng.randint(-4, 4)
            load = duration / 60 * max(avg_hr - 60, 0) / 100 * rng.uniform(2.2, 2.8)
            rows.append({
                "activity_id": f"demo-{day.isoformat()}-{sport.lower()}", "start_date": day.isoformat(), "start_time_local": start,
                "sport": sport, "name": {"Run": "Morning run", "Badminton": "Badminton doubles", "Walk": "Evening walk",
                                         "Football": "5-a-side football"}[sport],
                "duration_seconds": round(duration), "distance_meters": round(distance) if distance else None,
                "average_hr": avg_hr, "max_hr": avg_hr + rng.randint(22, 34),
                "average_speed": distance / duration if distance else None, "max_speed": None,
                "calories": round(duration / 60 * 10.5), "training_effect": round(rng.uniform(2.4, 4.2), 1),
                "anaerobic_te": round(rng.uniform(0.5, 2.8), 1), "te_label": label, "training_load": round(load, 1),
                **_zones(rng, duration, avg_hr),
                "steps": round(distance / 1.05) if sport == "Run" and distance else None,
                "cadence_spm": round(rng.uniform(162, 172), 1) if sport == "Run" else None,
                "stride_cm": round(rng.uniform(98, 108), 1) if sport == "Run" else None,
                "elevation_gain_m": round(rng.uniform(20, 140)) if sport in ("Run", "Walk") else None,
                "location_name": "Demo City", "is_pr": 1 if sport == "Run" and week in (2, 7, 11, 19, 23) else 0,
                "moderate_min": round(duration / 60 * 0.4), "vigorous_min": round(duration / 60 * 0.3),
            })
    # A recent long run so the "Double digits" badge and forecast have something to show.
    long_day = today - timedelta(days=today.weekday() + 1) if today.weekday() != 6 else today - timedelta(days=7)
    rows.append({**rows[0], "activity_id": f"demo-{long_day.isoformat()}-long", "start_date": long_day.isoformat(),
                 "start_time_local": "05:45", "name": "Sunday long run", "sport": "Run", "duration_seconds": 3960,
                 "distance_meters": 12100, "average_hr": 149, "training_load": 168.0, "te_label": "AEROBIC_BASE", "is_pr": 1})
    return rows


def _wellness(rng: random.Random, today: date, activities: list[dict[str, Any]]) -> list[dict[str, Any]]:
    loads: dict[str, float] = {}
    for a in activities:
        loads[a["start_date"]] = loads.get(a["start_date"], 0) + (a.get("training_load") or 0)
    rows = []
    hrv_baseline = 52.0
    for offset in range(WELLNESS_DAYS - 1, -1, -1):
        day = today - timedelta(days=offset)
        yesterday_load = loads.get((day - timedelta(days=1)).isoformat(), 0)
        fatigue = min(1.0, yesterday_load / 260)
        sleep = rng.gauss(7.2, 0.6) * 3600 - fatigue * 900
        deep, rem = sleep * rng.uniform(0.14, 0.2), sleep * rng.uniform(0.18, 0.24)
        awake = rng.uniform(600, 2400)
        hrv = hrv_baseline + rng.gauss(0, 4) - fatigue * 6
        score = max(40, min(96, round(62 + (sleep / 3600 - 6) * 12 + rng.gauss(0, 5))))
        bb_high = max(35, min(100, round(score * 0.9 + rng.gauss(8, 6))))
        rows.append({
            "metric_date": day.isoformat(), "sleep_seconds": round(sleep), "sleep_score": score,
            **_sleep_times(day, sleep + awake),
            "sleep_qualifier": "EXCELLENT" if score >= 90 else "GOOD" if score >= 80 else "FAIR" if score >= 60 else "POOR",
            "sleep_need_min": 480 + round(fatigue * 40), "deep_s": round(deep), "rem_s": round(rem), "awake_s": round(awake),
            "light_s": round(sleep - deep - rem), "hrv_ms": round(hrv), "hrv_weekly_avg": round(hrv_baseline + rng.gauss(0, 1.5)),
            "hrv_balanced_low": 46, "hrv_balanced_high": 60,
            "hrv_status": "BALANCED" if hrv >= 46 else "UNBALANCED", "resting_hr": round(52 + fatigue * 4 + rng.gauss(0, 1.2)),
            "stress": round(rng.uniform(18, 38)), "stress_qualifier": rng.choice(["CALM", "BALANCED", "STRESSFUL"]),
            "body_battery": bb_high, "bb_high": bb_high, "bb_low": max(5, bb_high - round(rng.uniform(45, 75))),
            "bb_charged": round(rng.uniform(45, 80)), "bb_drained": round(rng.uniform(45, 80)),
            "intensity_moderate": round(rng.uniform(5, 35)), "intensity_vigorous": round(yesterday_load / 8 + rng.uniform(0, 10)),
            "intensity_goal": 150, "calories_active": round(rng.uniform(450, 1100)), "calories_total": round(rng.uniform(2200, 2900)),
            "floors_up": round(rng.uniform(4, 22)), "floors_goal": 10, "respiration_avg": round(rng.uniform(13, 16), 1),
            "spo2_avg": round(rng.uniform(94, 98)), "vo2max": round(49 + (WELLNESS_DAYS - offset) * 0.012, 1) if offset % 3 == 0 else None,
        })
        hrv_baseline += rng.uniform(-0.1, 0.12)
    return rows


def _steps(rng: random.Random, today: date) -> list[dict[str, Any]]:
    rows = []
    for offset in range(JOURNEY_DAYS - 1, -1, -1):
        day = today - timedelta(days=offset)
        base = 11_000 if day.weekday() >= 5 else 9_200
        steps = max(1500, round(rng.gauss(base, 2600)))
        if offset == 0:
            steps = round(steps * 0.6)  # the day isn't over yet
        rows.append({"step_date": day.isoformat(), "steps": steps, "step_goal": 9000,
                     "distance_m": round(steps * rng.uniform(0.74, 0.79))})
    return rows


def _entries(today: date) -> list[dict[str, Any]]:
    return [{"date": (today - timedelta(days=offset)).isoformat(), "mood": mood, "energy": energy, "note": note, "tags": tags,
             "updated_at": None} for offset, mood, energy, note, tags in JOURNAL_NOTES]


def _sleep_times(day: date, in_bed_s: float) -> dict[str, str]:
    """Deterministic bedtime and wake time that don't draw from the shared RNG (other demo values stay put)."""
    wake = 6 * 60 + 30 + (day.toordinal() * 37) % 50 - 15 + (45 if day.weekday() >= 5 else 0)
    bed = (wake - round(in_bed_s / 60)) % 1440
    return {"sleep_start_local": f"{bed // 60:02d}:{bed % 60:02d}", "sleep_end_local": f"{wake // 60:02d}:{wake % 60:02d}"}


def _weather(today: date, activities: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Synthetic hourly weather (warm, humid city with seasons and a daily cycle).

    On run days the dew point also tracks how efficient that run was, so the demo shows a heat effect.
    That coupling is invented for the demo; it says nothing about real physiology.
    """
    rng = random.Random(7)  # separate stream: the other demo data must not change
    runs = {a["start_date"]: a["average_speed"] * 60 / a["average_hr"] for a in activities
            if a["sport"] == "Run" and a.get("average_speed") and a.get("average_hr")}
    mean_ef = statistics.fmean(runs.values()) if runs else 1.0
    rows = []
    for offset in range(ACTIVITY_WEEKS * 7 + 6, -1, -1):
        day = today - timedelta(days=offset)
        season = math.sin(2 * math.pi * (day.timetuple().tm_yday - 110) / 365)
        mean_t = 25 + 4 * season + rng.gauss(0, 1.2)
        mean_dew = mean_t - 7 + rng.gauss(0, 1.5)
        if day.isoformat() in runs:
            mean_dew -= (runs[day.isoformat()] - mean_ef) / mean_ef * 150
            mean_dew = max(5.0, min(mean_t + 2, mean_dew))
        for hour in range(24):
            t = mean_t + 5 * math.sin(2 * math.pi * (hour - 9) / 24)
            dew = min(t, mean_dew + rng.gauss(0, 0.3))
            rh = 100 * math.exp(17.625 * dew / (243.04 + dew)) / math.exp(17.625 * t / (243.04 + t))
            rows.append({"obs_date": day.isoformat(), "hour": hour, "temp_c": round(t, 1), "dew_point_c": round(dew, 1),
                         "rh": round(rh), "apparent_c": round(t + 0.33 * (rh / 100 * 6.105 * math.exp(17.27 * t / (237.7 + t))) - 4, 1)})
    return rows


@lru_cache(maxsize=2)
def dataset(today: date) -> DemoDataset:
    rng = random.Random(42)
    activities = _activities(rng, today)
    return DemoDataset(
        activities=activities,
        daily=_wellness(rng, today, activities),
        step_days=_steps(rng, today),
        entries=_entries(today),
        results=[
            {"result_id": 1, "event_date": (today - timedelta(days=48)).isoformat(), "distance_meters": 5000, "time_seconds": 1510, "label": "5K time trial"},
            {"result_id": 2, "event_date": (today - timedelta(days=19)).isoformat(), "distance_meters": 10000, "time_seconds": 3240, "label": "10K race"},
        ],
        weather=_weather(today, activities),
        preferences={"garmin_10k_minutes": 53.0, "journey_start_date": (today - timedelta(days=JOURNEY_DAYS - 1)).isoformat()},
    )


# --- GPS tracks (Explorer) ----------------------------------------------------------------------

DEMO_HOME = (47.40, 8.50)  # a fictional athlete's base; routes are synthetic shapes, not real paths
M_PER_DEG = 111_320.0


def _offset(origin: tuple[float, float], east_m: float, north_m: float) -> tuple[float, float]:
    lat, lon = origin
    return lat + north_m / M_PER_DEG, lon + east_m / (M_PER_DEG * math.cos(math.radians(lat)))


def _loop(rng: random.Random, centre: tuple[float, float], radius_m: float, step_m: float = 15.0) -> list[tuple[float, float]]:
    """A wobbly closed loop (ellipse with noise) starting at a random angle."""
    stretch, turn = rng.uniform(0.6, 1.4), rng.uniform(0, math.pi)
    n = max(24, int(2 * math.pi * radius_m / step_m))
    start = rng.uniform(0, 2 * math.pi)
    points = []
    for i in range(n + 1):
        a = start + 2 * math.pi * i / n
        x, y = radius_m * stretch * math.cos(a), radius_m / stretch * math.sin(a)
        x, y = x * math.cos(turn) - y * math.sin(turn), x * math.sin(turn) + y * math.cos(turn)
        wobble = 1 + 0.08 * math.sin(5 * a + start)
        points.append(_offset(centre, x * wobble + rng.gauss(0, 3), y * wobble + rng.gauss(0, 3)))
    return points


def _demo_route(activity: dict[str, Any], today: date) -> list[tuple[float, float]] | None:
    rng = random.Random(zlib.crc32(activity["activity_id"].encode()))  # per activity: other demo data is unaffected
    sport, distance = activity["sport"], activity.get("distance_meters") or 0
    age = (today - date.fromisoformat(activity["start_date"])).days
    reach = 1 - min(age, ACTIVITY_WEEKS * 7) / (ACTIVITY_WEEKS * 7)  # newer runs roam further
    heading = rng.uniform(0, 2 * math.pi)
    if sport == "Run":
        away = rng.uniform(0.3, 1.0) * (600 + 4500 * reach)
        centre = _offset(DEMO_HOME, away * math.cos(heading), away * math.sin(heading))
        return _loop(rng, centre, max(distance, 3000) / (2 * math.pi))
    if sport == "Walk":
        away = rng.uniform(0, 700)
        return _loop(rng, _offset(DEMO_HOME, away * math.cos(heading), away * math.sin(heading)), max(distance, 1500) / (2 * math.pi))
    if sport == "Football":
        pitch = _offset(DEMO_HOME, 1200, 300)
        return [_offset(pitch, rng.uniform(-50, 50), rng.uniform(-32, 32)) for _ in range(400)]
    return None  # badminton is indoors


@lru_cache(maxsize=2)
def tracks(today: date) -> tuple[dict[str, Any], ...]:
    """Stored-track rows (encoded polylines) for the demo athlete's outdoor activities."""
    from .services import tracks as trk

    out = []
    for a in dataset(today).activities:
        if (route := _demo_route(a, today)) is None:
            continue
        out.append({"activity_id": a["activity_id"], "start_date": a["start_date"], "start_time_local": a["start_time_local"],
                    "sport": a["sport"], "segments": [trk.encode(s) for s in trk.simplify_track([route])]})
    return tuple(out)
