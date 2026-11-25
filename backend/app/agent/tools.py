"""One registry of read-only tools over Signal's data.

The MCP server, Ask Signal and the weekly report all call these, so argument checks, output
trimming and privacy rules live in one place. Tools never write, never return raw Garmin payloads
and never return coordinates. Tools that aggregate (``summarize_metric``, ``compare_periods``,
``tag_effect``) exist so a language model never has to do arithmetic itself.
"""
from __future__ import annotations

import json
import statistics
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .. import clock, repository
from ..database import connection
from ..services.achievements import achievements_view
from ..services.datasource import DataSource, get_source
from ..services.journey import journey_view
from ..services.recovery import BASELINE_DAYS, recovery_view
from ..services.today import today_view
from ..services.training import training_view

MAX_WINDOW_DAYS = 366

Metric = Literal[
    "hrv_ms", "resting_hr", "sleep_score", "sleep_hours", "body_battery", "stress",
    "steps", "training_load", "active_minutes", "run_km", "distance_km", "mood", "energy",
]
METRIC_HELP = (
    "hrv_ms (nightly HRV, ms), resting_hr (bpm), sleep_score (0-100), sleep_hours, body_battery (daily high, 0-100), "
    "stress (daily average, 0-100), steps, training_load (sum of the day's activity loads), active_minutes (sum of the "
    "day's activity minutes), run_km (km run that day, Run activities only), distance_km (km over all activities that day), mood and energy (journal, 1-5)"
)
_DAILY_COLUMN = {"hrv_ms": "hrv_ms", "resting_hr": "resting_hr", "sleep_score": "sleep_score", "body_battery": "body_battery",
                 "stress": "stress"}

# Activity columns a tool may return (the normalised whitelist, never ``raw``).
ACTIVITY_FIELDS = (
    "activity_id", "start_date", "start_time_local", "sport", "name", "duration_seconds", "distance_meters", "average_hr",
    "max_hr", "average_speed", "calories", "training_effect", "anaerobic_te", "te_label", "training_load", "elevation_gain_m",
    "cadence_spm", "is_pr",
)
_PRIVATE_KEYS = {"raw", "raw_json", "methodology", "outline", "outlines"}


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoArgs(Args):
    pass


class DaysArgs(Args):
    days: int = Field(30, ge=7, le=365, description="How many days back from today")


class TrainingArgs(Args):
    days: int = Field(90, ge=7, le=365, description="How many days back from today")
    sport: str | None = Field(None, description="Optional sport filter, e.g. Run, Ride, Walk")


class RangeArgs(Args):
    start: date = Field(description="First day, YYYY-MM-DD")
    end: date = Field(description="Last day (inclusive), YYYY-MM-DD")

    @model_validator(mode="after")
    def _window(self):
        _check_window(self.start, self.end)
        return self


class ActivitiesArgs(RangeArgs):
    sport: str | None = Field(None, description="Optional sport filter, e.g. Run")
    limit: int = Field(30, ge=1, le=100)


class DayArgs(Args):
    day: date = Field(description="The day, YYYY-MM-DD")


class EntriesArgs(RangeArgs):
    tag: str | None = Field(None, description="Only entries carrying this tag")


class MetricRangeArgs(RangeArgs):
    metric: Metric = Field(description=METRIC_HELP)


class CompareArgs(Args):
    metric: Metric = Field(description=METRIC_HELP)
    a_start: date
    a_end: date
    b_start: date
    b_end: date

    @model_validator(mode="after")
    def _windows(self):
        _check_window(self.a_start, self.a_end)
        _check_window(self.b_start, self.b_end)
        return self


class WeekArgs(Args):
    week_start: date | None = Field(None, description="Monday that starts the week, YYYY-MM-DD; defaults to last week")


class TagEffectArgs(Args):
    tag: str = Field(description="A journal tag, e.g. alcohol, late-meal, sick")
    metric: Metric = Field(description=METRIC_HELP)
    lag_days: int = Field(1, ge=0, le=3, description="Compare the metric this many days after a tagged day (1 = the next day)")
    days: int = Field(180, ge=28, le=730, description="How far back to look")


def _check_window(start: date, end: date) -> None:
    if end < start:
        raise ValueError("end must be on or after start")
    if (end - start).days + 1 > MAX_WINDOW_DAYS:
        raise ValueError(f"the window may be at most {MAX_WINDOW_DAYS} days")


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[Args]
    fn: Callable[..., dict[str, Any]]  # fn(source, today, **validated_args)

    def input_schema(self) -> dict[str, Any]:
        return self.args.model_json_schema()


# --- helpers ---------------------------------------------------------------------------------

def _r(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(float(value), digits)


def _days(start: date, end: date) -> list[str]:
    return [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]


def series(source: DataSource, metric: str, start: date, end: date) -> list[dict[str, Any]]:
    """Daily values of ``metric`` in [start, end], skipping days with no value."""
    lo, hi = start.isoformat(), end.isoformat()
    values: dict[str, float] = {}
    if metric in _DAILY_COLUMN:
        column = _DAILY_COLUMN[metric]
        values = {r["metric_date"]: r[column] for r in source.daily(lo, hi) if r.get(column) is not None}
    elif metric == "sleep_hours":
        values = {r["metric_date"]: r["sleep_seconds"] / 3600 for r in source.daily(lo, hi) if r.get("sleep_seconds")}
    elif metric == "steps":
        values = {r["step_date"]: r["steps"] for r in source.step_days(lo, hi) if r.get("steps") is not None}
    elif metric in ("training_load", "active_minutes", "run_km", "distance_km"):
        days = set(_days(start, end))
        values = dict.fromkeys(days, 0.0)  # a day without activities counts as zero
        for a in source.activities(lo, hi):
            if metric == "training_load":
                values[a["start_date"]] += a.get("training_load") or 0
            elif metric == "active_minutes":
                values[a["start_date"]] += (a.get("duration_seconds") or 0) / 60
            elif metric == "distance_km" or a.get("sport") == "Run":
                values[a["start_date"]] += (a.get("distance_meters") or 0) / 1000
        values = {d: v for d, v in values.items() if d <= clock.today().isoformat()}
    elif metric in ("mood", "energy"):
        values = {e["date"]: e[metric] for e in source.entries(lo, hi) if e.get(metric) is not None}
    return [{"date": d, "value": _r(values[d], 2)} for d in sorted(values)]


def summarize(source: DataSource, metric: str, start: date, end: date) -> dict[str, Any]:
    rows = series(source, metric, start, end)
    values = [r["value"] for r in rows]
    out: dict[str, Any] = {"metric": metric, "start": start.isoformat(), "end": end.isoformat(), "n": len(values)}
    if values:
        out.update(total=_r(sum(values)), mean=_r(statistics.fmean(values)), median=_r(statistics.median(values)), min=_r(min(values)),
                   max=_r(max(values)), sd=_r(statistics.stdev(values)) if len(values) > 1 else None,
                   first_date=rows[0]["date"], last_date=rows[-1]["date"])
    return out


def compact(obj: Any, max_list: int = 40) -> Any:
    """Drop private or bulky keys and coordinates; keep only the most recent ``max_list`` items of long lists."""
    if isinstance(obj, dict):
        return {k: compact(v, max_list) for k, v in obj.items()
                if k not in _PRIVATE_KEYS and "latitude" not in k.lower() and "longitude" not in k.lower() and k not in ("lat", "lon")}
    if isinstance(obj, list):
        items = [compact(v, max_list) for v in obj]
        if len(items) > max_list:
            dated = all(isinstance(i, dict) and isinstance(i.get("date") or i.get("start_date"), str) for i in items)
            kept = items[-max_list:] if dated and _ascending(items) else items[:max_list]
            return [*kept, {"_truncated": len(items) - max_list}]
        return items
    if isinstance(obj, float):
        return round(obj, 3)
    return obj


def _ascending(items: list[dict[str, Any]]) -> bool:
    first, last = (items[0].get("date") or items[0].get("start_date")), (items[-1].get("date") or items[-1].get("start_date"))
    return first <= last


# --- tool functions --------------------------------------------------------------------------

def _get_today(source: DataSource, today: date) -> dict[str, Any]:
    since = (today - timedelta(days=400)).isoformat()
    return today_view(source.activities(since), source.daily(since), source.step_days(), source.entries(since),
                      source.notes(), source.preferences(), today=today)


def _get_recovery(source: DataSource, today: date, days: int) -> dict[str, Any]:
    since = (today - timedelta(days=days + BASELINE_DAYS)).isoformat()
    return recovery_view(source.daily(since), days=days, today=today)


def _get_training(source: DataSource, today: date, days: int, sport: str | None) -> dict[str, Any]:
    return training_view(source.activities(), source.daily(), source.results(), source.preferences(), days=days, sport=sport, today=today)


def _list_activities(source: DataSource, today: date, start: date, end: date, sport: str | None, limit: int) -> dict[str, Any]:
    rows = source.activities(start.isoformat(), end.isoformat())
    if sport:
        rows = [a for a in rows if a["sport"].lower() == sport.lower()]
    rows.sort(key=lambda a: (a["start_date"], a.get("start_time_local") or ""), reverse=True)
    items = [{k: a.get(k) for k in ACTIVITY_FIELDS} for a in rows[:limit]]
    for item in items:
        if item.get("average_speed") and item.get("distance_meters"):
            item["pace_s_per_km"] = round(1000 / item["average_speed"])
        if item.get("duration_seconds"):
            item["duration_minutes"] = round(item["duration_seconds"] / 60, 1)
    return {"total": len(rows), "returned": len(items), "items": items}


def _get_day(source: DataSource, today: date, day: date) -> dict[str, Any]:
    from ..services import journal

    if day > today:
        return {"error": "That day hasn't happened yet."}
    key = day.isoformat()
    since = (day - timedelta(days=BASELINE_DAYS + 1)).isoformat()
    return journal.day_view(key, source.activities(), source.daily(since, key), source.step_days(key, key), source.entries(key, key),
                            source.notes(), today=today)


def _get_journal_entries(source: DataSource, today: date, start: date, end: date, tag: str | None) -> dict[str, Any]:
    rows = source.entries(start.isoformat(), end.isoformat())
    if tag:
        rows = [e for e in rows if tag.lower() in [t.lower() for t in e.get("tags") or []]]
    return {"count": len(rows), "entries": [{k: e.get(k) for k in ("date", "mood", "energy", "tags", "note")} for e in rows]}


def _get_daily_series(source: DataSource, today: date, metric: str, start: date, end: date) -> dict[str, Any]:
    rows = series(source, metric, start, end)
    return {"metric": metric, "n": len(rows), "values": rows}


def _summarize_metric(source: DataSource, today: date, metric: str, start: date, end: date) -> dict[str, Any]:
    return summarize(source, metric, start, end)


def _compare_periods(source: DataSource, today: date, metric: str, a_start: date, a_end: date, b_start: date, b_end: date) -> dict[str, Any]:
    a, b = summarize(source, metric, a_start, a_end), summarize(source, metric, b_start, b_end)
    out: dict[str, Any] = {"metric": metric, "a": a, "b": b}
    if a.get("mean") is not None and b.get("mean") is not None:
        out["diff_b_minus_a"] = _r(b["mean"] - a["mean"])
        out["pct_change_b_vs_a"] = _r(100 * (b["mean"] - a["mean"]) / a["mean"]) if a["mean"] else None
    return out


def _tag_effect(source: DataSource, today: date, tag: str, metric: str, lag_days: int, days: int) -> dict[str, Any]:
    start = today - timedelta(days=days - 1)
    tagged = {e["date"] for e in source.entries(start.isoformat(), today.isoformat())
              if tag.lower() in [t.lower() for t in e.get("tags") or []]}
    values = {r["date"]: r["value"] for r in series(source, metric, start, today)}
    after = {(date.fromisoformat(d) + timedelta(days=lag_days)).isoformat() for d in tagged}
    with_tag = [v for d, v in values.items() if d in after]
    without = [v for d, v in values.items() if d not in after]
    out: dict[str, Any] = {
        "tag": tag, "metric": metric, "lag_days": lag_days, "tagged_days": len(tagged),
        "after_tag": {"n": len(with_tag), "mean": _r(statistics.fmean(with_tag)) if with_tag else None},
        "other_days": {"n": len(without), "mean": _r(statistics.fmean(without)) if without else None},
        "note": "Descriptive only: a difference here is an association, not proof of cause.",
    }
    if with_tag and without:
        out["diff"] = _r(out["after_tag"]["mean"] - out["other_days"]["mean"])
    if len(with_tag) < 5:
        out["caution"] = "Fewer than 5 tagged days: too few to read anything into."
    return out


def _get_journey(source: DataSource, today: date) -> dict[str, Any]:
    return journey_view(source.step_days(), source.daily(), source.preferences(), today=today, home=source.home())


def _get_achievements(source: DataSource, today: date) -> dict[str, Any]:
    return achievements_view(source.activities(), source.step_days(), source.daily(), source.entries(), today=today,
                             explorer=source.explorer()["activities"])


def _weather_view(source: DataSource, today: date, days: int) -> dict[str, Any]:
    from ..services import weather

    since = (today - timedelta(days=max(days, 365))).isoformat()
    return weather.activities_view(source.activities(since), source.weather(since), days=days, today=today,
                                   enabled=True, has_home=True)


def _get_activity_weather(source: DataSource, today: date, days: int) -> dict[str, Any]:
    view = _weather_view(source, today, days)
    if not any(a["conditions"] for a in view["activities"]):
        return {"activities": [], "note": "No weather data: switch on Weather context in Settings and set a home city."}
    return {"activities": view["activities"], "note": "heat_penalty_pct is the expected slowdown from heat and humidity "
            "(coaching rule of thumb); adjusted pace is the equivalent pace in cool conditions."}


def _get_heat_sensitivity(source: DataSource, today: date) -> dict[str, Any]:
    return _weather_view(source, today, 365)["sensitivity"]


def _get_weekly_report(source: DataSource, today: date, week_start: date | None) -> dict[str, Any]:
    from ..services import weekly

    start = weekly.week_bounds(week_start or today - timedelta(days=7))[0]
    if start > today:
        return {"error": "That week hasn't started yet."}
    if not source.readonly:
        with connection() as db:
            if stored := repository.get_weekly_report(db, start.isoformat()):
                return stored
    return weekly.build(source, start, None)


def _get_forecasts(source: DataSource, today: date) -> dict[str, Any]:
    if source.readonly:  # the demo athlete has no forecasts
        return {"items": []}
    with connection() as db:
        return {"items": repository.list_predictions(db, None, today.isoformat())}


_TOOL_LIST = [
    Tool("get_today", "Today's snapshot: readiness and its parts, last night's sleep, Body Battery, steps, weekly intensity minutes, "
         "streaks, the latest activity and week-over-week observations.", NoArgs, _get_today),
    Tool("get_recovery", "Recovery over the last N days: readiness series, nightly HRV against its normal band, sleep stages, "
         "resting heart rate against its 30-day baseline, stress and Body Battery, plus period averages.", DaysArgs, _get_recovery),
    Tool("get_training", "Training over the last N days: weekly volume by sport, daily load with acute (7-day) and chronic (28-day) "
         "load and their ratio, heart-rate zones, VO2 max trend, personal records and a 10K forecast.", TrainingArgs, _get_training),
    Tool("list_activities", "Individual workouts between two dates (newest first): sport, duration, distance, pace, heart rate, "
         "training effect and load.", ActivitiesArgs, _list_activities),
    Tool("get_day", "Everything about one day: its workouts, sleep, HRV, readiness, steps and the journal entry.", DayArgs, _get_day),
    Tool("get_journal_entries", "Journal entries between two dates: mood and energy (1-5), tags and the note. Optionally filter by tag.",
         EntriesArgs, _get_journal_entries),
    Tool("get_daily_series", f"One value per day for a metric between two dates. Metrics: {METRIC_HELP}.", MetricRangeArgs, _get_daily_series),
    Tool("summarize_metric", "Statistics for a metric between two dates: n, total, mean, median, min, max, sd. Use this instead "
         f"of computing totals or averages yourself (e.g. total training_load last week). Metrics: {METRIC_HELP}.", MetricRangeArgs, _summarize_metric),
    Tool("compare_periods", "Compare a metric between period A and period B: both summaries plus the difference and % change "
         f"(B vs A). Use this for 'this week vs last week' questions. Metrics: {METRIC_HELP}.", CompareArgs, _compare_periods),
    Tool("tag_effect", "How a metric differs on days after journal days carrying a tag versus other days (e.g. HRV the night "
         "after 'alcohol'). Use lag_days=0 for the tagged days themselves (e.g. mood on days tagged 'great sleep'). "
         "Descriptive association only.", TagEffectArgs, _tag_effect),
    Tool("get_journey", "Lifetime steps as a walk around the Earth: totals, milestones reached and ETAs, landmarks and fun facts.",
         NoArgs, _get_journey),
    Tool("get_achievements", "Streaks (step goal, active days, journal) and earned badges.", NoArgs, _get_achievements),
    Tool("get_activity_weather", "Outdoor workouts in the last N days with temperature, dew point and humidity during the "
         "workout, the expected heat slowdown (%) and the heat-adjusted pace (seconds per km).", DaysArgs, _get_activity_weather),
    Tool("get_heat_sensitivity", "This person's own heat sensitivity: % change in running efficiency per +5 °C dew point, "
         "with a 95% interval, or a note that there isn't enough evidence yet.", NoArgs, _get_heat_sensitivity),
    Tool("get_weekly_report", "The weekly report for one Monday-to-Sunday week: training totals vs the 4-week average, sleep, "
         "HRV and resting HR vs their 60-day normal, steps, journal mood and tags, plus the written summary.", WeekArgs, _get_weekly_report),
    Tool("get_forecasts", "Model forecasts from Signal ML (tomorrow's HRV and resting HR, step milestones), when switched on.",
         NoArgs, _get_forecasts),
]
TOOLS: dict[str, Tool] = {t.name: t for t in _TOOL_LIST}


def register(tool: Tool) -> None:
    """Add a tool from another module (weather, weekly report)."""
    TOOLS[tool.name] = tool


def run_tool(name: str, raw_args: dict[str, Any] | None, mode: str) -> dict[str, Any]:
    """Validate arguments, run the tool against demo or live data, and return compact JSON-safe output.

    Raises ``KeyError`` for an unknown tool and pydantic ``ValidationError`` for bad arguments.
    """
    tool = TOOLS[name]
    args = tool.args.model_validate(raw_args or {})
    today = clock.today()
    result = tool.fn(get_source(mode, today), today, **{k: getattr(args, k) for k in type(args).model_fields})
    out = compact(result)
    json.dumps(out)  # fail loudly here rather than in a transport
    return out
