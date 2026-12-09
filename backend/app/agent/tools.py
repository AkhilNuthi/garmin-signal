"""One registry of read-only tools over Signal's data.

The MCP server, Ask Signal and the weekly report all call these, so argument checks, output
trimming and privacy rules live in one place. Tools never write, never return raw Garmin payloads
and never return coordinates. Tools that aggregate (``summarize_metric``, ``compare_periods``,
``tag_effect``) exist so a language model never has to do arithmetic itself.
"""
from __future__ import annotations

import json
import re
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
from . import science, stats

MAX_WINDOW_DAYS = 366

Metric = Literal[
    "hrv_ms", "hrv_weekly_avg", "resting_hr", "sleep_score", "sleep_hours", "bedtime", "wake_time", "deep_sleep_hours", "rem_sleep_hours",
    "light_sleep_hours", "awake_hours", "sleep_need_hours", "body_battery", "body_battery_low", "body_battery_charged",
    "body_battery_drained", "stress", "spo2", "respiration", "vo2max", "intensity_minutes", "calories_burned", "active_calories_burned",
    "floors", "steps", "step_km",
    "training_load", "active_minutes", "activity_count", "run_km", "distance_km", "activity_avg_hr", "pace_s_per_km",
    "mood", "energy",
]
METRIC_HELP = (
    "Wellness (one value per day): hrv_ms (nightly HRV, ms), hrv_weekly_avg (ms), resting_hr (bpm), sleep_score (0-100), "
    "sleep_hours, bedtime and wake_time (clock times; read the *_clock fields, e.g. mean_clock), deep_sleep_hours, rem_sleep_hours, light_sleep_hours, awake_hours, sleep_need_hours, body_battery "
    "(daily high, 0-100), body_battery_low, body_battery_charged, body_battery_drained, stress (daily average, 0-100), "
    "spo2 (%), respiration (breaths/min), vo2max (ml/kg/min), intensity_minutes (moderate + 2 x vigorous, Garmin's rule), "
    "calories_burned and active_calories_burned (energy burned per the watch, not food eaten), floors (climbed), steps (daily total), step_km (daily walking distance). "
    "Workouts (summed per day; the optional sport filter applies only to these): training_load, active_minutes, "
    "activity_count, distance_km, run_km (Run only), activity_avg_hr (bpm, days with workouts), pace_s_per_km (seconds per km, "
    "days with workouts that have distance). Journal: mood and energy (1-5)"
)
_DAILY_COLUMN = {"hrv_ms": "hrv_ms", "hrv_weekly_avg": "hrv_weekly_avg", "resting_hr": "resting_hr", "sleep_score": "sleep_score",
                 "body_battery": "body_battery", "body_battery_low": "bb_low", "body_battery_charged": "bb_charged",
                 "body_battery_drained": "bb_drained", "stress": "stress", "spo2": "spo2_avg", "respiration": "respiration_avg",
                 "vo2max": "vo2max", "calories_burned": "calories_total", "active_calories_burned": "calories_active", "floors": "floors_up"}
_DAILY_HOURS = {"sleep_hours": ("sleep_seconds", 3600), "deep_sleep_hours": ("deep_s", 3600), "rem_sleep_hours": ("rem_s", 3600),
                "light_sleep_hours": ("light_s", 3600), "awake_hours": ("awake_s", 3600), "sleep_need_hours": ("sleep_need_min", 60)}
_SUMMED = ("training_load", "active_minutes", "activity_count", "run_km", "distance_km")
_ACTIVITY_METRICS = (*_SUMMED, "activity_avg_hr", "pace_s_per_km")
# The per-session value of each summed metric, for per-workout stats next to the per-day ones.
_PER_WORKOUT = {
    "run_km": lambda a: (a.get("distance_meters") or 0) / 1000, "distance_km": lambda a: (a.get("distance_meters") or 0) / 1000,
    "active_minutes": lambda a: (a.get("duration_seconds") or 0) / 60, "training_load": lambda a: a.get("training_load") or 0,
}
_ADDITIVE = (*_SUMMED, "steps", "step_km", "intensity_minutes", "calories_burned", "active_calories_burned", "floors",
             *_DAILY_HOURS)  # metrics where a total over days means something
_CLOCK = {"bedtime": "sleep_start_local", "wake_time": "sleep_end_local"}


def _minutes(clock_text: str, metric: str) -> int:
    h, m = (int(x) for x in clock_text.split(":"))
    minutes = h * 60 + m
    return minutes + 1440 if metric == "bedtime" and minutes < 12 * 60 else minutes  # after-midnight bedtimes sort late


def _clock_ms(seconds: float) -> str:
    """Seconds as m:ss, the way paces are written (400 -> "6:40")."""
    s = round(seconds)
    return f"{s // 60}:{s % 60:02d}"


def _clock(minutes: float) -> str:
    m = round(minutes) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


METRIC_REF = "Metric name; what each one means and its unit is listed in the summarize_metric tool description"
SPORT_HELP = "Optional sport filter for workout metrics, e.g. Run, Walk, Football"

# Activity columns a tool may return (the normalised whitelist, never ``raw``).
ACTIVITY_FIELDS = (
    "activity_id", "start_date", "start_time_local", "sport", "name", "duration_seconds", "distance_meters", "average_hr",
    "max_hr", "average_speed", "calories", "training_effect", "anaerobic_te", "te_label", "training_load", "elevation_gain_m",
    "cadence_spm", "is_pr",
)
_PRIVATE_KEYS = {"raw", "raw_json", "methodology", "outline", "outlines"}

Unit = Literal["km", "mi", "m", "s", "min", "h", "s_per_km", "s_per_mi", "min_per_km", "min_per_mi", "kg", "lb"]
_UNIT_ALIASES = {"mile": "mi", "miles": "mi", "kilometre": "km", "kilometres": "km", "kilometer": "km", "kilometers": "km",
                 "metres": "m", "meters": "m", "seconds": "s", "sec": "s", "minutes": "min", "mins": "min", "hours": "h", "hr": "h",
                 "hrs": "h", "min_per_mile": "min_per_mi", "s_per_mile": "s_per_mi", "sec_per_mile": "s_per_mi",
                 "pace_per_mile": "min_per_mi", "pace_per_km": "min_per_km", "sec_per_km": "s_per_km", "lbs": "lb", "pounds": "lb"}
# unit -> (kind, size in the kind's base unit: metres, seconds, seconds per metre, kilograms)
_UNITS: dict[str, tuple[str, float]] = {
    "km": ("distance", 1000), "mi": ("distance", 1609.344), "m": ("distance", 1),
    "s": ("time", 1), "min": ("time", 60), "h": ("time", 3600),
    "s_per_km": ("pace", 1 / 1000), "s_per_mi": ("pace", 1 / 1609.344),
    "min_per_km": ("pace", 60 / 1000), "min_per_mi": ("pace", 60 / 1609.344),
    "kg": ("mass", 1), "lb": ("mass", 0.45359237),
}


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoArgs(Args):
    pass


class DaysArgs(Args):
    days: int = Field(30, ge=7, le=365, description="How many days back from today")


class TrainingArgs(Args):
    days: int = Field(90, ge=7, le=365, description="How many days back from today")
    sport: str | None = Field(None, description="Optional sport filter, e.g. Run, Ride, Walk")


WINDOW_HELP = ("Preferred over start/end: name the window and the dates are worked out exactly. One of today, yesterday, "
               "this_week, last_week, week_before_last, this_month, last_month, last_N_days (e.g. last_14_days, last_90_days), "
               "a calendar month as YYYY-MM (e.g. 2026-09 for September 2026), or one day as YYYY-MM-DD")
_WINDOW_ONLY = {"window", "a_window", "b_window"}  # resolved into dates; never passed to the tool function


class RangeArgs(Args):
    window: str | None = Field(None, description=WINDOW_HELP)

    @model_validator(mode="before")
    @classmethod
    def _one_day(cls, data: Any) -> Any:
        if isinstance(data, dict) and "day" in data and "day" not in cls.model_fields:  # "day": X means a one-day window
            data = dict(data)
            day = data.pop("day")
            if not (data.get("window") or data.get("start")) or (data.get("window") or "").startswith("last_"):
                data["window"] = str(day)
        return data

    start: date | None = Field(None, description="First day, YYYY-MM-DD (or use window)")
    end: date | None = Field(None, description="Last day (inclusive), YYYY-MM-DD (or use window)")

    @model_validator(mode="after")
    def _window(self):
        if self.window:
            self.start, self.end = resolve_window(self.window, clock.today())
        if self.start is None or self.end is None:
            raise ValueError("give window, or both start and end")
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
    metric: Metric = Field(description=METRIC_REF)
    sport: str | None = Field(None, description=SPORT_HELP)


class PeriodArgs(MetricRangeArgs):
    period: Literal["week", "month"] = Field("week", description="Group by Monday-to-Sunday weeks or calendar months")


class TopDaysArgs(MetricRangeArgs):
    n: int = Field(5, ge=1, le=20, description="How many days to return")
    order: Literal["highest", "lowest"] = "highest"


class TopActivitiesArgs(RangeArgs):
    by: Literal["distance_km", "duration_minutes", "training_load", "average_hr", "pace_s_per_km", "elevation_gain_m", "calories"] = Field(
        description="What to rank by. For pace, 'lowest' is fastest")
    n: int = Field(5, ge=1, le=20)
    order: Literal["highest", "lowest"] = "highest"
    sport: str | None = Field(None, description="Optional sport filter, e.g. Run")


class CorrelateArgs(RangeArgs):
    x: Metric = Field(description="First metric. " + METRIC_REF)
    y: Metric = Field(description="Second metric, the same list of names")
    lag_days: int = Field(0, ge=0, le=3, description="Pair x on a day with y this many days later (1 = training load today vs HRV tomorrow)")
    sport: str | None = Field(None, description=SPORT_HELP)


class ActivityArgs(Args):
    activity_id: str = Field(description="activity_id from list_activities or top_activities")


class CompareArgs(Args):
    metric: Metric = Field(description=METRIC_REF)
    sport: str | None = Field(None, description=SPORT_HELP)
    a_window: str | None = Field(None, description="Period A by name. " + WINDOW_HELP)

    @model_validator(mode="before")
    @classmethod
    def _one_metric(cls, data: Any) -> Any:
        """Both periods share one metric; models sometimes send a_metric/b_metric by analogy with a_window."""
        if isinstance(data, dict) and "metric" not in data and data.get("a_metric") and data.get("a_metric") == data.get("b_metric"):
            data = {k: v for k, v in data.items() if k not in ("a_metric", "b_metric")} | {"metric": data["a_metric"]}
        return data

    b_window: str | None = Field(None, description="Period B by name, same names as a_window")
    a_start: date | None = None
    a_end: date | None = None
    b_start: date | None = None
    b_end: date | None = None

    @model_validator(mode="after")
    def _windows(self):
        if self.a_window:
            self.a_start, self.a_end = resolve_window(self.a_window, clock.today())
        if self.b_window:
            self.b_start, self.b_end = resolve_window(self.b_window, clock.today())
        if None in (self.a_start, self.a_end, self.b_start, self.b_end):
            raise ValueError("give a_window and b_window, or all four of a_start, a_end, b_start, b_end")
        _check_window(self.a_start, self.a_end)
        _check_window(self.b_start, self.b_end)
        return self


class WeekArgs(Args):
    week_start: date | None = Field(None, description="Monday that starts the week, YYYY-MM-DD; defaults to last week")


class TagEffectArgs(Args):
    tag: str = Field(description="A journal tag, e.g. alcohol, late-meal, sick")
    metric: Metric = Field(description=METRIC_REF)
    lag_days: int = Field(1, ge=0, le=3, description="Compare the metric this many days after a tagged day (1 = the next day)")
    days: int = Field(180, ge=28, le=730, description="How far back to look")


class ScienceArgs(Args):
    query: str = Field(min_length=2, max_length=200, description="Topic in a few words, e.g. 'alcohol hrv', 'how many steps a day', 'acute chronic load ratio'")
    n: int = Field(3, ge=1, le=5, description="How many entries to return")


class ConvertArgs(Args):
    value: float = Field(description="The number exactly as a tool returned it")
    from_unit: Unit = Field(description="Its unit: km, mi, m, s, min, h, pace s_per_km / s_per_mi / min_per_km / min_per_mi, kg, lb")
    to_unit: Unit = Field(description="The unit the question asks for, of the same kind")

    @model_validator(mode="before")
    @classmethod
    def _aliases(cls, data: Any) -> Any:
        if isinstance(data, dict):
            data = {k: _UNIT_ALIASES.get(str(v).strip().lower(), v) if k in ("from_unit", "to_unit") else v for k, v in data.items()}
        return data


def resolve_window(name: str, today: date) -> tuple[date, date]:
    """Exact first and last day for a window name (see WINDOW_HELP). A month that's still running ends today."""
    name = name.strip().lower().replace(" ", "_")
    monday = today - timedelta(days=today.weekday())
    first = today.replace(day=1)
    fixed = {
        "today": (today, today), "yesterday": (today - timedelta(days=1),) * 2, "this_week": (monday, today),
        "last_week": (monday - timedelta(days=7), monday - timedelta(days=1)),
        "week_before_last": (monday - timedelta(days=14), monday - timedelta(days=8)),
        "this_month": (first, today),
        "last_month": ((first - timedelta(days=1)).replace(day=1), first - timedelta(days=1)),
    }
    if name in fixed:
        return fixed[name]
    if m := re.fullmatch(r"last_(\d+)_days?", name):
        return today - timedelta(days=int(m.group(1)) - 1), today
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", name):
        day = date.fromisoformat(name)
        return day, day
    if m := re.fullmatch(r"(\d{4})-(\d{2})", name):
        year, month = int(m.group(1)), int(m.group(2))
        if not 1 <= month <= 12:
            raise ValueError(f"unknown month {name}")
        start = date(year, month, 1)
        if start > today:
            raise ValueError("that month hasn't started yet")
        return start, min(date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1), today)
    raise ValueError(f"unknown window {name!r}. {WINDOW_HELP}")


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


def _activity_values(activities: list[dict[str, Any]], metric: str, start: date, end: date) -> dict[str, float]:
    if metric in _SUMMED:
        values = dict.fromkeys(_days(start, end), 0.0)  # a day without activities counts as zero
        for a in activities:
            if metric == "training_load":
                values[a["start_date"]] += a.get("training_load") or 0
            elif metric == "active_minutes":
                values[a["start_date"]] += (a.get("duration_seconds") or 0) / 60
            elif metric == "activity_count":
                values[a["start_date"]] += 1
            elif metric == "distance_km" or a.get("sport") == "Run":
                values[a["start_date"]] += (a.get("distance_meters") or 0) / 1000
        return {d: v for d, v in values.items() if d <= clock.today().isoformat()}
    by_day: dict[str, list[dict[str, Any]]] = {}
    for a in activities:
        by_day.setdefault(a["start_date"], []).append(a)
    values = {}
    for d, acts in by_day.items():
        if metric == "activity_avg_hr":
            hrs = [(a["average_hr"], a.get("duration_seconds") or 1) for a in acts if a.get("average_hr")]
            if hrs:  # duration-weighted mean of the day's workouts
                values[d] = sum(h * w for h, w in hrs) / sum(w for _, w in hrs)
        else:
            moving = [a for a in acts if a.get("distance_meters") and a.get("duration_seconds")]
            if moving:
                values[d] = sum(a["duration_seconds"] for a in moving) / (sum(a["distance_meters"] for a in moving) / 1000)
    return values


def series(source: DataSource, metric: str, start: date, end: date, sport: str | None = None) -> list[dict[str, Any]]:
    """Daily values of ``metric`` in [start, end], skipping days with no value."""
    lo, hi = start.isoformat(), end.isoformat()
    values: dict[str, float] = {}
    if metric in _DAILY_COLUMN:
        column = _DAILY_COLUMN[metric]
        values = {r["metric_date"]: r[column] for r in source.daily(lo, hi) if r.get(column) is not None}
    elif metric in _CLOCK:
        column = _CLOCK[metric]
        values = {r["metric_date"]: _minutes(r[column], metric) for r in source.daily(lo, hi) if r.get(column)}
    elif metric in _DAILY_HOURS:
        column, per = _DAILY_HOURS[metric]
        values = {r["metric_date"]: r[column] / per for r in source.daily(lo, hi) if r.get(column)}
    elif metric == "intensity_minutes":
        values = {r["metric_date"]: (r.get("intensity_moderate") or 0) + 2 * (r.get("intensity_vigorous") or 0)
                  for r in source.daily(lo, hi) if r.get("intensity_moderate") is not None or r.get("intensity_vigorous") is not None}
    elif metric == "steps":
        values = {r["step_date"]: r["steps"] for r in source.step_days(lo, hi) if r.get("steps") is not None}
    elif metric == "step_km":
        values = {r["step_date"]: r["distance_m"] / 1000 for r in source.step_days(lo, hi) if r.get("distance_m") is not None}
    elif metric in _ACTIVITY_METRICS:
        acts = [a for a in source.activities(lo, hi) if not sport or a["sport"].lower() == sport.lower()]
        values = _activity_values(acts, metric, start, end)
    elif metric in ("mood", "energy"):
        values = {e["date"]: e[metric] for e in source.entries(lo, hi) if e.get(metric) is not None}
    if metric in _CLOCK:
        return [{"date": d, "value": values[d], "clock": _clock(values[d])} for d in sorted(values)]
    return [{"date": d, "value": _r(values[d], 2)} for d in sorted(values)]


def summarize(source: DataSource, metric: str, start: date, end: date, sport: str | None = None) -> dict[str, Any]:
    rows = series(source, metric, start, end, sport)
    values = [r["value"] for r in rows]
    out: dict[str, Any] = {"metric": metric, "start": start.isoformat(), "end": end.isoformat(), "n": len(values)}
    if metric in _ACTIVITY_METRICS:
        # "How many runs?" must come from sessions, not days: summed metrics have a row for every day, rest days included
        kind = sport or ("Run" if metric == "run_km" else None)
        sessions = [a for a in source.activities(start.isoformat(), end.isoformat()) if not kind or a["sport"].lower() == kind.lower()]
        out = {"metric": metric, "start": out["start"], "end": out["end"], "workouts": len(sessions), "days": out["n"]}
    if sport:
        out["sport"] = sport
    if values:
        if metric in _ADDITIVE:
            out["total"] = _r(sum(values))
        out.update(mean=_r(statistics.fmean(values)), median=_r(statistics.median(values)), min=_r(min(values)),
                   max=_r(max(values)), sd=_r(statistics.stdev(values)) if len(values) > 1 else None,
                   first_date=rows[0]["date"], last_date=rows[-1]["date"])
        if metric in _CLOCK:  # minutes after midnight are for sorting only; give the model clock times
            for key in ("mean", "median", "min", "max"):
                out[f"{key}_clock"] = _clock(out.pop(key))
            out["sd_minutes"] = out.pop("sd")
        if metric in _PER_WORKOUT and "workouts" in out:
            # Summed metrics have a value for every calendar day, rest days as 0, so their min is often 0 and their
            # mean is per day. Models read those as per-workout figures ("your shortest run was 0 km"); say which is which.
            per = [v for v in (_PER_WORKOUT[metric](a) for a in sessions) if v]
            out["stats_are"] = "per calendar day, days without a workout count as 0"
            if per:
                out["per_workout"] = {"mean": _r(statistics.fmean(per)), "min": _r(min(per)), "max": _r(max(per))}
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
            item["pace_per_km"] = _clock_ms(item["pace_s_per_km"])
        if item.get("duration_seconds"):
            item["duration_minutes"] = round(item["duration_seconds"] / 60, 1)
    out: dict[str, Any] = {"total": len(rows), "returned": len(items), "items": items}
    if not rows:
        earlier = [x for x in source.activities(None, (start - timedelta(days=1)).isoformat())
                   if not sport or x["sport"].lower() == sport.lower()]
        if earlier:
            out["hint"] = (f"None between {start} and {end}. The most recent {sport or 'activity'} before that was on "
                           f"{max(x['start_date'] for x in earlier)}; search a window that includes it.")
    return out


def _get_day(source: DataSource, today: date, day: date) -> dict[str, Any]:
    from ..services import journal

    if day > today:
        return {"error": "That day hasn't happened yet."}
    key = day.isoformat()
    since = (day - timedelta(days=BASELINE_DAYS + 1)).isoformat()
    view = journal.day_view(key, source.activities(), source.daily(since, key), source.step_days(key, key), source.entries(key, key),
                            source.notes(), today=today)
    # Hand the model ready-made hours, km and differences so it never converts or subtracts itself.
    wellness = view.get("wellness") or {}
    if sleep := wellness.get("sleep"):
        sleep["seconds_note"] = "Stage values are in seconds; the *_hours fields are the same values in hours."
        for stage in ("seconds", "deep", "light", "rem", "awake"):
            if sleep.get(stage) is not None:
                sleep[f"{'total' if stage == 'seconds' else stage}_hours"] = round(sleep[stage] / 3600, 1)
                sleep[f"{'total' if stage == 'seconds' else stage}_minutes"] = round(sleep[stage] / 60)
    if sleep is not None and (row := next(iter(source.daily(key, key)), None)):
        sleep["bedtime"], sleep["wake_time"] = row.get("sleep_start_local"), row.get("sleep_end_local")
    if (steps := wellness.get("steps")) and steps.get("value") is not None and steps.get("goal"):
        steps["over_goal_by"] = steps["value"] - steps["goal"]
        steps["goal_met"] = steps["value"] >= steps["goal"]
    for a in view.get("activities") or []:
        if a.get("duration_seconds"):
            a["duration_minutes"] = round(a["duration_seconds"] / 60, 1)
        if a.get("distance_meters"):
            a["distance_km"] = round(a["distance_meters"] / 1000, 2)
    return view


def _get_journal_entries(source: DataSource, today: date, start: date, end: date, tag: str | None) -> dict[str, Any]:
    rows = source.entries(start.isoformat(), end.isoformat())
    if tag:
        rows = [e for e in rows if tag.lower() in [t.lower() for t in e.get("tags") or []]]
    return {"count": len(rows), "entries": [{k: e.get(k) for k in ("date", "mood", "energy", "tags", "note")} for e in rows]}


def _get_daily_series(source: DataSource, today: date, metric: str, start: date, end: date, sport: str | None) -> dict[str, Any]:
    rows = series(source, metric, start, end, sport)
    return {"metric": metric, "n": len(rows), "values": rows}


def _summarize_metric(source: DataSource, today: date, metric: str, start: date, end: date, sport: str | None) -> dict[str, Any]:
    return summarize(source, metric, start, end, sport)


def _metric_by_period(source: DataSource, today: date, metric: str, start: date, end: date, sport: str | None,
                      period: str) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in series(source, metric, start, end, sport):
        d = date.fromisoformat(row["date"])
        key = (d - timedelta(days=d.weekday())).isoformat() if period == "week" else d.strftime("%Y-%m")
        groups.setdefault(key, []).append(row)
    out = []
    for key in sorted(groups):
        rows = groups[key]
        first, last = date.fromisoformat(rows[0]["date"]), date.fromisoformat(rows[-1]["date"])
        out.append({"period": key, **{k: v for k, v in summarize(source, metric, first, last, sport).items()
                                      if k in ("n", "workouts", "days", "total", "mean", "min", "max", "mean_clock", "min_clock", "max_clock")}})
    return {"metric": metric, "period": period, "sport": sport, "periods": out,
            "note": "Weeks are labelled by their Monday. The first and last periods may be partial."}


def _top_days(source: DataSource, today: date, metric: str, start: date, end: date, sport: str | None, n: int,
              order: str) -> dict[str, Any]:
    rows = sorted(series(source, metric, start, end, sport), key=lambda r: r["value"], reverse=order == "highest")
    return {"metric": metric, "order": order, "days_with_data": len(rows), "top": rows[:n]}


def _activity_items(source: DataSource, start: date, end: date, sport: str | None) -> list[dict[str, Any]]:
    rows = [a for a in source.activities(start.isoformat(), end.isoformat()) if not sport or a["sport"].lower() == sport.lower()]
    items = [{k: a.get(k) for k in ACTIVITY_FIELDS} for a in rows]
    for item in items:
        if item.get("average_speed") and item.get("distance_meters"):
            item["pace_s_per_km"] = round(1000 / item["average_speed"])
            item["pace_per_km"] = _clock_ms(item["pace_s_per_km"])
        if item.get("distance_meters"):
            item["distance_km"] = round(item["distance_meters"] / 1000, 2)
        if item.get("duration_seconds"):
            item["duration_minutes"] = round(item["duration_seconds"] / 60, 1)
    return items


def _top_activities(source: DataSource, today: date, start: date, end: date, by: str, n: int, order: str,
                    sport: str | None) -> dict[str, Any]:
    field = {"average_hr": "average_hr"}.get(by, by)
    items = [i for i in _activity_items(source, start, end, sport) if i.get(field) is not None]
    items.sort(key=lambda i: i[field], reverse=order == "highest")
    return {"by": by, "order": order, "considered": len(items), "top": items[:n]}


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sx = sum((x - mx) ** 2 for x in xs) ** 0.5
    sy = sum((y - my) ** 2 for y in ys) ** 0.5
    return None if not sx or not sy else sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / (sx * sy)


def _correlate(source: DataSource, today: date, start: date, end: date, x: str, y: str, lag_days: int,
               sport: str | None) -> dict[str, Any]:
    xs = {r["date"]: r["value"] for r in series(source, x, start, end, sport)}
    ys = {r["date"]: r["value"] for r in series(source, y, start, end + timedelta(days=lag_days), sport)}
    pairs = [(v, ys[(date.fromisoformat(d) + timedelta(days=lag_days)).isoformat()]) for d, v in xs.items()
             if (date.fromisoformat(d) + timedelta(days=lag_days)).isoformat() in ys]
    out: dict[str, Any] = {"x": x, "y": y, "lag_days": lag_days, "n_pairs": len(pairs),
                           "note": "Correlation describes how two series move together; it is not proof that one causes the other."}
    if len(pairs) >= 3:
        r = _pearson([p[0] for p in pairs], [p[1] for p in pairs])
        out["r"] = _r(r, 2) if r is not None else None
        if r is not None:
            size = abs(r)
            out["strength"] = "negligible" if size < 0.1 else "weak" if size < 0.3 else "moderate" if size < 0.5 else "strong"
            out["direction"] = "positive" if r > 0 else "negative"
            test = stats.pearson_test(r, len(pairs))
            if test["p_value"] is not None:
                out["p_value"] = _r(test["p_value"], 3)
                out["r_ci95"] = [_r(test["ci95_low"], 2), _r(test["ci95_high"], 2)]
            out["evidence"] = stats.evidence_label(test["p_value"])
            out["summary"] = (f"r = {out['r']} over {len(pairs)} paired days: a {out['strength']} {out['direction']} association"
                              + (f" (95% CI {out['r_ci95'][0]} to {out['r_ci95'][1]}, p = {out['p_value']}; evidence: {out['evidence']})."
                                 if "r_ci95" in out else "."))
    if len(pairs) < 20:
        out["caution"] = "Fewer than 20 paired days: treat the result as a rough hint."
    return out


def _get_activity(source: DataSource, today: date, activity_id: str) -> dict[str, Any]:
    from ..services import weather

    match = next((a for a in source.activities() if str(a["activity_id"]) == activity_id), None)
    if match is None:
        return {"error": f"No activity with id {activity_id}. Find ids with list_activities."}
    day = date.fromisoformat(match["start_date"])
    item = _activity_items(source, day, day, None)
    out = next(i for i in item if str(i["activity_id"]) == activity_id)
    if note := source.notes().get(match["activity_id"]) or source.notes().get(activity_id):
        out["rpe"], out["note"] = note.get("rpe"), note.get("note")
    hourly = weather.index_hourly(source.weather(match["start_date"], match["start_date"]))
    if conditions := weather.activity_conditions(match, hourly):
        out["weather"] = conditions
    return out


def _get_race_results(source: DataSource, today: date) -> dict[str, Any]:
    results = []
    for r in sorted(source.results(), key=lambda r: r["event_date"]):
        item = {k: r.get(k) for k in ("event_date", "label", "distance_meters", "time_seconds")}
        if r.get("distance_meters") and r.get("time_seconds"):
            item["pace_s_per_km"] = round(r["time_seconds"] / (r["distance_meters"] / 1000))
            item["pace_per_km"] = _clock_ms(item["pace_s_per_km"])
            h, rest = divmod(int(r["time_seconds"]), 3600)
            item["time"] = f"{h}:{rest // 60:02d}:{rest % 60:02d}" if h else f"{rest // 60}:{rest % 60:02d}"
        results.append(item)
    best: dict[int, dict[str, Any]] = {}
    for item in results:
        dist = item.get("distance_meters")
        if dist and item.get("time_seconds") and (dist not in best or item["time_seconds"] < best[dist]["time_seconds"]):
            best[dist] = item
    return {"results": results, "best_by_distance": list(best.values()),
            "note": "Results the person logged in Signal (races and time trials). Workouts marked is_pr come from list_activities."}


def _compare_periods(source: DataSource, today: date, metric: str, sport: str | None, a_start: date, a_end: date, b_start: date,
                     b_end: date) -> dict[str, Any]:
    a, b = summarize(source, metric, a_start, a_end, sport), summarize(source, metric, b_start, b_end, sport)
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
    if test := stats.welch_test(with_tag, without):
        out["diff_ci95"] = [_r(test["ci95_low"]), _r(test["ci95_high"])]
        out["ci_level"] = 95
        out["p_value"] = _r(test["p_value"], 3) if test["p_value"] is not None else None
        out["evidence"] = stats.evidence_label(test["p_value"])
        if test["hedges_g"] is not None:
            out["effect_size_g"] = _r(test["hedges_g"], 2)
            out["effect_size"] = stats.effect_label(test["hedges_g"])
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


def _convert(source: DataSource, today: date, value: float, from_unit: str, to_unit: str) -> dict[str, Any]:
    (kind_a, size_a), (kind_b, size_b) = _UNITS[from_unit], _UNITS[to_unit]
    if kind_a != kind_b:
        return {"error": f"Can't convert {kind_a} ({from_unit}) to {kind_b} ({to_unit})."}
    result = value * size_a / size_b
    out: dict[str, Any] = {"value": round(result, 2), "unit": to_unit, "from": {"value": value, "unit": from_unit}}
    if to_unit in ("s", "s_per_km", "s_per_mi", "min_per_km", "min_per_mi"):  # paces and short durations read as m:ss
        seconds = round(result * (60 if to_unit.startswith("min") else 1))
        out["clock"] = f"{seconds // 60}:{seconds % 60:02d}" + (" /km" if to_unit.endswith("km") else " /mi" if to_unit.endswith("mi") else "")
    return out


def _lookup_science(source: DataSource, today: date, query: str, n: int) -> dict[str, Any]:
    found = science.search(query, n)
    if not found:
        return {"results": [], "available_topics": science.topics(),
                "note": "No vetted research on this in Signal's library. Say so; do not cite research from memory."}
    return {"results": [{k: v for k, v in e.items() if k != "keywords"} for e in found],
            "note": "Cite only these entries, as (first author, year). Population research describes groups, not this person; "
                    "pair it with their own data and keep the evidence strength in view."}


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
    Tool("get_daily_series", "One value per day for a metric between two dates.", MetricRangeArgs, _get_daily_series),
    Tool("summarize_metric", "Statistics for a metric between two dates: n, total, mean, median, min, max, sd. Use this instead "
         f"of computing totals or averages yourself (e.g. total training_load last week). Metrics: {METRIC_HELP}.", MetricRangeArgs, _summarize_metric),
    Tool("compare_periods", "Compare a metric between period A and period B: both summaries plus the difference and % change "
         "(B vs A). Use this for 'this week vs last week' questions.", CompareArgs, _compare_periods),
    Tool("metric_by_period", "Only when the question asks for a breakdown by week or by month (e.g. km run each week in "
         "October): the metric totalled and averaged per period. For one period's total or average use summarize_metric.", PeriodArgs, _metric_by_period),
    Tool("top_days", "The N days with the highest or lowest value of a metric between two dates (e.g. best sleep score, most "
         "steps, lowest resting HR).", TopDaysArgs, _top_days),
    Tool("top_activities", "The N workouts with the highest or lowest distance, duration, load, average HR, pace or elevation "
         "between two dates (e.g. longest run; fastest run: by=pace_s_per_km, order=lowest). Not for the most recent workout: use list_activities.", TopActivitiesArgs, _top_activities),
    Tool("correlate", "Pearson correlation between two daily metrics over a period, optionally with a lag (e.g. training_load "
         "today vs hrv_ms tomorrow: lag_days=1). Returns r, strength, direction, the number of paired days, a p-value, a 95% interval for r and an "
         "evidence label. Association only.",
         CorrelateArgs, _correlate),
    Tool("get_activity", "One workout in full: all its numbers, the person's RPE and note, and the weather during it.",
         ActivityArgs, _get_activity),
    Tool("get_race_results", "Race results and time trials the person logged (date, label, distance, time, pace) and the best "
         "time at each distance.", NoArgs, _get_race_results),
    Tool("tag_effect","How a metric differs on days after journal days carrying a tag versus other days (e.g. HRV the night "
         "after 'alcohol'). Use lag_days=0 for the tagged days themselves (e.g. mood on days tagged 'great sleep'). "
         "Returns both means, the difference with its 95% interval, a p-value (Welch), Hedges' g effect size and an evidence "
         "label. Association only.", TagEffectArgs, _tag_effect),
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
    Tool("convert", "Convert a number another tool returned into the unit the question asks for: km/mi/m, s/min/h, pace "
         "s_per_km/s_per_mi, kg/lb. Use it whenever the question names a unit the tools don't give (miles, minutes per mile, "
         "minutes instead of hours); quote its value, or clock for paces.", ConvertArgs, _convert),
    Tool("lookup_science", "Vetted sports-science and sleep research from Signal's library: a claim, its evidence strength and "
         "citation (e.g. alcohol and HRV, sleep need, caffeine timing, acute:chronic load, taper, steps and health, heat). Use it "
         "for 'why', 'is this normal' or 'what does research say' questions, and to explain what a value means.",
         ScienceArgs, _lookup_science),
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
    result = tool.fn(get_source(mode, today), today, **{k: getattr(args, k) for k in type(args).model_fields if k not in _WINDOW_ONLY})
    out = compact(result)
    json.dumps(out)  # fail loudly here rather than in a transport
    return out
