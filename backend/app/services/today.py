"""The Today page: a composed snapshot of readiness, movement, sleep and momentum."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from . import explorer
from .achievements import DEFAULT_STEP_GOAL, achievements_view, goal_met
from .common import days_between, index_by, iso, week_start
from .journey import journey_view
from .methods import method
from .observations import observed_patterns
from .recovery import latest_row, readiness
from .training import activity_summary, load_model

DEFAULT_INTENSITY_GOAL = 150


def today_view(activities: list[dict[str, Any]], daily: list[dict[str, Any]], step_days: list[dict[str, Any]],
               entries: list[dict[str, Any]], notes: dict[str, Any], preferences: dict[str, Any], *, today: date,
               explorer_rows: list[dict[str, Any]] | None = None, tracks: list[dict[str, Any]] | None = None,
               zones: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    ordered_daily = sorted(daily, key=lambda r: r["metric_date"])
    wellness_row = latest_row(ordered_daily, today, "hrv_ms", "sleep_score", "resting_hr", "bb_high")
    sleep_row = latest_row(ordered_daily, today, "sleep_seconds")
    battery_row = latest_row(ordered_daily, today, "bb_high")
    steps_by_day = index_by(step_days, "step_date")
    step_today = steps_by_day.get(iso(today))
    latest_steps = step_today or next((d for d in sorted(step_days, key=lambda d: d["step_date"], reverse=True) if d["step_date"] <= iso(today)), None)

    monday = week_start(today)
    metrics = index_by(ordered_daily, "metric_date")
    week_rows = [metrics[iso(d)] for d in days_between(monday, today) if iso(d) in metrics]
    moderate = sum(r.get("intensity_moderate") or 0 for r in week_rows)
    vigorous = sum(r.get("intensity_vigorous") or 0 for r in week_rows)
    goal = next((r["intensity_goal"] for r in reversed(week_rows) if r.get("intensity_goal")), DEFAULT_INTENSITY_GOAL)

    entry_dates = {e["date"] for e in entries}
    week = []
    for d in days_between(monday, monday + timedelta(days=6)):
        key = iso(d)
        acts = [a for a in activities if a["start_date"] == key]
        step = steps_by_day.get(key)
        week.append({
            "date": key, "is_future": d > today, "sports": sorted({a["sport"] for a in acts}),
            "training_seconds": round(sum(a.get("duration_seconds") or 0 for a in acts)),
            "steps": step["steps"] if step else None, "step_goal_met": goal_met(step) if step else False,
            "has_entry": key in entry_dates,
        })

    model = load_model(activities, ordered_daily)
    latest_activity = max(activities, key=lambda a: (a["start_date"], a.get("start_time_local") or ""), default=None)
    achievements = achievements_view(activities, step_days, ordered_daily, entries, today=today, explorer=explorer_rows)
    latest_route = explorer.route_cards(tracks or [], explorer_rows or [], zones or [],
                                        {str(latest_activity["activity_id"])}) if latest_activity else {}
    earned = sorted((b for b in achievements["badges"] if b["earned"]), key=lambda b: b["earned_on"], reverse=True)
    journey = journey_view(step_days, ordered_daily, preferences, today=today)

    return {
        "date": iso(today),
        "as_of": {
            "wellness": wellness_row["metric_date"] if wellness_row else None,
            "steps": latest_steps["step_date"] if latest_steps else None,
            "activities": latest_activity["start_date"] if latest_activity else None,
        },
        "readiness": readiness(wellness_row, ordered_daily),
        "sleep": {
            "date": sleep_row["metric_date"], "score": sleep_row.get("sleep_score"), "qualifier": sleep_row.get("sleep_qualifier"),
            "seconds": sleep_row.get("sleep_seconds"), "need_minutes": sleep_row.get("sleep_need_min"),
            "stages": {"deep": sleep_row.get("deep_s"), "light": sleep_row.get("light_s"), "rem": sleep_row.get("rem_s"), "awake": sleep_row.get("awake_s")},
        } if sleep_row else None,
        "body_battery": {
            "date": battery_row["metric_date"], "high": battery_row.get("bb_high"), "low": battery_row.get("bb_low"),
            "charged": battery_row.get("bb_charged"), "drained": battery_row.get("bb_drained"),
        } if battery_row else None,
        "steps": {
            "date": latest_steps["step_date"], "value": latest_steps["steps"],
            "goal": latest_steps.get("step_goal") or DEFAULT_STEP_GOAL, "distance_m": latest_steps.get("distance_m"),
        } if latest_steps else None,
        "intensity_week": {"moderate": round(moderate), "vigorous": round(vigorous),
                           "weighted": round(moderate + 2 * vigorous), "goal": round(goal),
                           "methodology": method("intensity_minutes")},
        "streaks": achievements["streaks"],
        "week": week,
        "latest_activity": activity_summary(latest_activity, model, notes, latest_route.get(str(latest_activity["activity_id"])))
        if latest_activity else None,
        "explorer_latest": explorer.latest_new_ground(explorer_rows or [], activities, today=today),
        "observations": observed_patterns(activities, ordered_daily, today),
        "observations_methodology": method("observations"),
        "journey": {
            "configured": journey["configured"], "steps": journey["totals"]["steps"], "distance_m": journey["totals"]["distance_m"],
            "earth_progress": journey["earth"]["progress"], "next_milestone": journey["next_milestone"],
        },
        "latest_badge": earned[0] if earned else None,
        "badges_earned": achievements["earned_count"],
    }
