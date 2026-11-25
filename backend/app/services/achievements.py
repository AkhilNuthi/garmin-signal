"""Streaks and badges, computed deterministically from history (nothing is stored)."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from .common import iso, parse, week_start
from .journey import EVEREST_M, FLOOR_HEIGHT_M

DEFAULT_STEP_GOAL = 10_000


def goal_met(day: dict[str, Any]) -> bool:
    return (day.get("steps") or 0) >= (day.get("step_goal") or DEFAULT_STEP_GOAL)


def streak(dates: set[str], today: date) -> dict[str, int]:
    """Current and longest run of consecutive dates.

    Today only ever extends a streak: an unfinished day does not break it.
    """
    longest = run = 0
    previous: date | None = None
    for day in sorted(parse(d) for d in dates if d <= iso(today)):
        run = run + 1 if previous and (day - previous).days == 1 else 1
        longest = max(longest, run)
        previous = day
    cursor = today if iso(today) in dates else today - timedelta(days=1)
    current = 0
    while iso(cursor) in dates:
        current += 1
        cursor -= timedelta(days=1)
    return {"current": current, "longest": longest}


@dataclass(frozen=True)
class Badge:
    id: str
    title: str
    description: str
    icon: str
    category: str
    evaluate: Callable[[Context], tuple[str | None, float]]


@dataclass
class Context:
    activities: list[dict[str, Any]]
    step_days: list[dict[str, Any]]
    daily: list[dict[str, Any]]
    entries: list[dict[str, Any]]
    today: date
    explorer: list[dict[str, Any]] = field(default_factory=list)  # activity_explorer rows, oldest first


def _first(rows: list[dict[str, Any]], predicate: Callable[[dict[str, Any]], bool], key: str = "start_date") -> str | None:
    hits = sorted(r[key] for r in rows if predicate(r))
    return hits[0] if hits else None


def _first_10k(ctx: Context) -> tuple[str | None, float]:
    runs = [a for a in ctx.activities if a["sport"] == "Run" and a.get("distance_meters")]
    best = max((a["distance_meters"] for a in runs), default=0)
    return _first(runs, lambda a: a["distance_meters"] >= 10_000), min(1.0, best / 10_000)


def _century_month(ctx: Context) -> tuple[str | None, float]:
    totals: dict[str, float] = defaultdict(float)
    reached: str | None = None
    for a in sorted((a for a in ctx.activities if a["sport"] == "Run"), key=lambda a: a["start_date"]):
        month = a["start_date"][:7]
        totals[month] += (a.get("distance_meters") or 0) / 1000
        if reached is None and totals[month] >= 100:
            reached = a["start_date"]
    return reached, min(1.0, max(totals.values(), default=0) / 100)


def _multisport_week(ctx: Context) -> tuple[str | None, float]:
    weeks: dict[str, set[str]] = defaultdict(set)
    reached: str | None = None
    for a in sorted(ctx.activities, key=lambda a: a["start_date"]):
        week = iso(week_start(parse(a["start_date"])))
        weeks[week].add(a["sport"])
        if reached is None and len(weeks[week]) >= 3:
            reached = a["start_date"]
    return reached, min(1.0, max((len(s) for s in weeks.values()), default=0) / 3)


def _time_badge(predicate: Callable[[str], bool]) -> Callable[[Context], tuple[str | None, float]]:
    def evaluate(ctx: Context) -> tuple[str | None, float]:
        hit = _first(ctx.activities, lambda a: bool(a.get("start_time_local")) and predicate(a["start_time_local"]))
        return hit, 1.0 if hit else 0.0
    return evaluate


def _big_step_day(ctx: Context) -> tuple[str | None, float]:
    best = max((d["steps"] for d in ctx.step_days if d.get("steps")), default=0)
    return _first(ctx.step_days, lambda d: (d.get("steps") or 0) >= 30_000, "step_date"), min(1.0, best / 30_000)


def _everest(ctx: Context) -> tuple[str | None, float]:
    climbed = 0.0
    for row in sorted(ctx.daily, key=lambda r: r["metric_date"]):
        climbed += (row.get("floors_up") or 0) * FLOOR_HEIGHT_M
        if climbed >= EVEREST_M:
            return row["metric_date"], 1.0
    return None, climbed / EVEREST_M


def _goal_streak(days: int) -> Callable[[Context], tuple[str | None, float]]:
    def evaluate(ctx: Context) -> tuple[str | None, float]:
        run, best, previous = 0, 0, None
        for d in sorted((d for d in ctx.step_days if goal_met(d)), key=lambda d: d["step_date"]):
            current = parse(d["step_date"])
            run = run + 1 if previous and (current - previous).days == 1 else 1
            previous = current
            best = max(best, run)
            if run >= days:
                return d["step_date"], 1.0
        return None, best / days
    return evaluate


def _consistency(ctx: Context) -> tuple[str | None, float]:
    """Four consecutive weeks with at least three sessions each."""
    counts: dict[date, int] = defaultdict(int)
    for a in ctx.activities:
        counts[week_start(parse(a["start_date"]))] += 1
    run, best, previous = 0, 0, None
    for week in sorted(w for w, n in counts.items() if n >= 3):
        run = run + 1 if previous and (week - previous).days == 7 else 1
        previous = week
        best = max(best, run)
        if run >= 4:
            return iso(week + timedelta(days=6)), 1.0
    return None, best / 4


def _journal_week(ctx: Context) -> tuple[str | None, float]:
    dates = sorted(e["date"] for e in ctx.entries)
    return (dates[6] if len(dates) >= 7 else None), min(1.0, len(dates) / 7)


def _pr_hunter(ctx: Context) -> tuple[str | None, float]:
    prs = sorted(a["start_date"] for a in ctx.activities if a.get("is_pr"))
    return (prs[4] if len(prs) >= 5 else None), min(1.0, len(prs) / 5)



def _explorer(key: str, target: int) -> Callable[[Context], tuple[str | None, float]]:
    """First activity whose explorer stat ``key`` reached ``target`` (exact date from the replay)."""
    def evaluate(ctx: Context) -> tuple[str | None, float]:
        rows = sorted(ctx.explorer, key=lambda r: r["start_date"])
        hit = next((r["start_date"] for r in rows if r[key] >= target), None)
        return hit, max((r[key] for r in rows), default=0) / target
    return evaluate


BADGES: tuple[Badge, ...] = (
    Badge("first_10k", "Double digits", "Run 10 km in a single activity", "medal", "running", _first_10k),
    Badge("century_month", "Century month", "Run 100 km in one calendar month", "calendar-check", "running", _century_month),
    Badge("pr_hunter", "PR hunter", "Set five personal records", "trophy", "running", _pr_hunter),
    Badge("multisport_week", "Renaissance athlete", "Three different sports in one week", "shapes", "training", _multisport_week),
    Badge("consistency", "Clockwork", "Three sessions a week, four weeks running", "repeat", "training", _consistency),
    Badge("early_bird", "Early bird", "Start an activity before 6 am", "sunrise", "training", _time_badge(lambda t: t < "06:00")),
    Badge("night_owl", "Night owl", "Start an activity after 9 pm", "moon-star", "training", _time_badge(lambda t: t >= "21:00")),
    Badge("goal_streak_7", "Week of wins", "Hit your step goal 7 days in a row", "flame", "steps", _goal_streak(7)),
    Badge("goal_streak_30", "Unstoppable", "Hit your step goal 30 days in a row", "flame", "steps", _goal_streak(30)),
    Badge("big_step_day", "Step marathon", "Walk 30,000 steps in one day", "footprints", "steps", _big_step_day),
    Badge("everest", "Summit", "Climb Everest's height in floors", "mountain", "steps", _everest),
    Badge("journal_week", "Dear diary", "Write seven journal entries", "notebook-pen", "journal", _journal_week),
    Badge("pathfinder", "Pathfinder", "Visit 100 map tiles", "compass", "explorer", _explorer("total_after", 100)),
    Badge("cartographer", "Cartographer", "Visit 500 map tiles", "map", "explorer", _explorer("total_after", 500)),
    Badge("square_one", "Square one", "Fill a 5×5 square of tiles", "square", "explorer", _explorer("max_square_after", 5)),
    Badge("ten_by_ten", "Ten by ten", "Fill a 10×10 square of tiles", "grid-3x3", "explorer", _explorer("max_square_after", 10)),
    Badge("new_ground", "New ground", "Unlock 10 new tiles in one activity", "sparkles", "explorer", _explorer("new_tiles", 10)),
    Badge("home_turf", "Home turf", "Grow your cluster to 50 tiles", "house", "explorer", _explorer("cluster_after", 50)),
)


def achievements_view(activities: list[dict[str, Any]], step_days: list[dict[str, Any]], daily: list[dict[str, Any]],
                      entries: list[dict[str, Any]], *, today: date, explorer: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    ctx = Context(activities, step_days, daily, entries, today, explorer or [])
    badges = []
    for badge in BADGES:
        earned_on, progress = badge.evaluate(ctx)
        badges.append({"id": badge.id, "title": badge.title, "description": badge.description, "icon": badge.icon,
                       "category": badge.category, "earned": earned_on is not None, "earned_on": earned_on,
                       "progress": 1.0 if earned_on else round(max(0.0, min(1.0, progress)), 3)})
    return {
        "streaks": {
            "step_goal": streak({d["step_date"] for d in step_days if goal_met(d)}, today),
            "active_days": streak({a["start_date"] for a in activities}, today),
            "journal": streak({e["date"] for e in entries}, today),
        },
        "badges": badges,
        "earned_count": sum(1 for b in badges if b["earned"]),
    }
