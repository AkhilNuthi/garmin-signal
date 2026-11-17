"""The athlete's journal: a month calendar, a day page and a year heatmap."""
from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from .achievements import DEFAULT_STEP_GOAL, goal_met
from .common import days_between, index_by, iso, mean, round_or_none
from .recovery import readiness_by_day
from .training import activity_load, activity_summary, proxy_factor

HEATMAP_METRICS = ("minutes", "load", "steps")


def _group_activities(activities: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for a in sorted(activities, key=lambda a: (a["start_date"], a.get("start_time_local") or "")):
        grouped[a["start_date"]].append(a)
    return grouped


def month_bounds(month: str) -> tuple[date, date]:
    year, mon = (int(part) for part in month.split("-"))
    return date(year, mon, 1), date(year, mon, calendar.monthrange(year, mon)[1])


def month_view(month: str, activities: list[dict[str, Any]], daily: list[dict[str, Any]], step_days: list[dict[str, Any]],
               entries: list[dict[str, Any]], *, today: date) -> dict[str, Any]:
    first, last = month_bounds(month)
    end = min(last, today)
    factor = proxy_factor(activities)
    by_day = _group_activities(a for a in activities if iso(first) <= a["start_date"] <= iso(last))
    metrics = index_by(daily, "metric_date")
    steps = index_by(step_days, "step_date")
    notes = index_by(entries, "date")
    scores = readiness_by_day(daily, since=iso(first))

    days = []
    if first <= today:
        for day in days_between(first, end):
            key = iso(day)
            acts = by_day.get(key, [])
            metric = metrics.get(key, {})
            step = steps.get(key)
            entry = notes.get(key)
            days.append({
                "date": key,
                "activities": [{"activity_id": a["activity_id"], "sport": a["sport"], "name": a["name"],
                                "start_time": a.get("start_time_local"), "duration_seconds": a.get("duration_seconds"),
                                "distance_meters": a.get("distance_meters"), "te_label": a.get("te_label"),
                                "is_pr": bool(a.get("is_pr"))} for a in acts],
                "training_seconds": round(sum(a.get("duration_seconds") or 0 for a in acts)),
                "load": round(sum(activity_load(a, factor)[0] for a in acts), 1),
                "steps": step["steps"] if step else None,
                "step_goal": (step.get("step_goal") or DEFAULT_STEP_GOAL) if step else None,
                "step_goal_met": goal_met(step) if step else False,
                "sleep_score": metric.get("sleep_score"),
                "readiness": scores[key]["score"] if key in scores else None,
                "entry": {"mood": entry["mood"], "energy": entry["energy"], "tags": entry["tags"], "has_note": bool(entry["note"])} if entry else None,
            })
    month_acts = [a for acts in by_day.values() for a in acts]
    sport_counts: dict[str, int] = defaultdict(int)
    for a in month_acts:
        sport_counts[a["sport"]] += 1
    return {
        "month": month,
        "first_weekday": first.weekday(),
        "days_in_month": last.day,
        "summary": {
            "active_days": len(by_day),
            "sessions": len(month_acts),
            "training_seconds": round(sum(a.get("duration_seconds") or 0 for a in month_acts)),
            "run_km": round(sum(a.get("distance_meters") or 0 for a in month_acts if a["sport"] == "Run") / 1000, 1),
            "steps": sum(d["steps"] or 0 for d in days),
            "step_goal_days": sum(1 for d in days if d["step_goal_met"]),
            "avg_sleep_score": round_or_none(mean(d["sleep_score"] for d in days), 0),
            "entries": sum(1 for d in days if d["entry"]),
            "prs": sum(1 for a in month_acts if a.get("is_pr")),
            "sports": [{"sport": s, "sessions": n} for s, n in sorted(sport_counts.items(), key=lambda x: -x[1])],
        },
        "days": days,
    }


def day_view(day: str, activities: list[dict[str, Any]], daily: list[dict[str, Any]], step_days: list[dict[str, Any]],
             entries: list[dict[str, Any]], notes: dict[str, Any], *, today: date) -> dict[str, Any]:
    factor = proxy_factor(activities)
    metric = index_by(daily, "metric_date").get(day, {})
    step = index_by(step_days, "step_date").get(day)
    entry = index_by(entries, "date").get(day)
    scores = readiness_by_day(daily, since=day)
    current = date.fromisoformat(day)
    return {
        "date": day,
        "is_today": day == iso(today),
        "prev_date": iso(current - timedelta(days=1)),
        "next_date": iso(current + timedelta(days=1)) if current < today else None,
        "activities": [activity_summary(a, factor, notes) for a in _group_activities(a for a in activities if a["start_date"] == day).get(day, [])],
        "readiness": scores.get(day),
        "wellness": {
            "sleep": {"score": metric.get("sleep_score"), "seconds": metric.get("sleep_seconds"), "qualifier": metric.get("sleep_qualifier"),
                      "deep": metric.get("deep_s"), "light": metric.get("light_s"), "rem": metric.get("rem_s"), "awake": metric.get("awake_s")},
            "hrv": {"value": metric.get("hrv_ms"), "status": metric.get("hrv_status"),
                    "band_low": metric.get("hrv_balanced_low"), "band_high": metric.get("hrv_balanced_high")},
            "resting_hr": metric.get("resting_hr"),
            "stress": metric.get("stress"),
            "body_battery": {"high": metric.get("bb_high"), "low": metric.get("bb_low")},
            "steps": {"value": step["steps"], "goal": step.get("step_goal"), "distance_m": step.get("distance_m")} if step else None,
            "floors_up": metric.get("floors_up"),
            "intensity": {"moderate": metric.get("intensity_moderate"), "vigorous": metric.get("intensity_vigorous")},
            "calories_active": metric.get("calories_active"),
        },
        "entry": entry,
    }


def heatmap(activities: list[dict[str, Any]], step_days: list[dict[str, Any]], *, metric: str, days: int, today: date) -> dict[str, Any]:
    start = today - timedelta(days=days - 1)
    values: dict[str, float] = defaultdict(float)
    if metric == "steps":
        for d in step_days:
            if d.get("steps"):
                values[d["step_date"]] = d["steps"]
    else:
        factor = proxy_factor(activities)
        for a in activities:
            values[a["start_date"]] += (a.get("duration_seconds") or 0) / 60 if metric == "minutes" else activity_load(a, factor)[0]
    series = [{"date": iso(d), "value": round(values.get(iso(d), 0), 1)} for d in days_between(start, today)]
    return {"metric": metric, "start": iso(start), "end": iso(today), "max": max((p["value"] for p in series), default=0), "days": series}
