"""The compact engine's plan: what a tiny model writes instead of calling tools in rounds.

A plan is one flat JSON object. Every call uses the same small set of optional fields (metric, window, ...), so a
270M-parameter model only has to fill slots, and Ollama's ``format`` turns the schema below into a grammar: the model
cannot name an unknown tool or metric, or write broken JSON. ``calls_for`` then maps the slots onto each tool's own
arguments (a window becomes a day, a week start or a number of days where the tool wants one) and validates them.
"""
from __future__ import annotations

import json
import re
import typing
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from pydantic import ValidationError

from .. import clock
from ..agent.tools import TOOLS, Metric, Unit, resolve_window

KINDS = ("data", "science", "untracked", "medical", "other")
STATS = ("mean", "total", "max", "min", "latest", "count")
MAX_CALLS = 3
# The tools a plan may use. "convert" is left out: a unit asked for goes in "unit" and the answer is converted in code.
PLAN_TOOLS = tuple(name for name in TOOLS if name != "convert")
METRICS = typing.get_args(Metric)
UNITS = typing.get_args(Unit)
_CALL_FIELDS = ("tool", "metric", "window", "a_window", "b_window", "day", "sport", "stat", "n", "order", "by", "x", "y",
                "lag_days", "tag", "period", "query", "unit")
# Sport names as the data has them ("Run"); models write "running", "soccer" ...
SPORTS = {"run": "Run", "running": "Run", "runs": "Run", "jog": "Run", "jogging": "Run", "walk": "Walk", "walking": "Walk",
          "walks": "Walk", "football": "Football", "soccer": "Football", "badminton": "Badminton", "swim": "Swim", "swimming": "Swim",
          "ride": "Ride", "cycling": "Ride", "bike": "Ride", "biking": "Ride", "hike": "Hike", "hiking": "Hike"}
_MAPPED = {"window", "a_window", "b_window", "day", "stat", "unit"}  # slots the engine reads or turns into other arguments


def schema() -> dict[str, Any]:
    """JSON Schema for Ollama's ``format``: plain types and enums only, no $ref, so any grammar backend accepts it."""
    nullable = lambda s: {"anyOf": [s, {"type": "null"}]}  # noqa: E731
    text = {"type": "string", "maxLength": 60}
    call = {
        "type": "object",
        "properties": {
            "tool": {"type": "string", "enum": list(PLAN_TOOLS)},
            "metric": nullable({"type": "string", "enum": list(METRICS)}),
            "window": nullable(text), "a_window": nullable(text), "b_window": nullable(text), "day": nullable(text),
            "sport": nullable(text),
            "stat": nullable({"type": "string", "enum": list(STATS)}),
            "n": nullable({"type": "integer", "minimum": 1, "maximum": 20}),
            "order": nullable({"type": "string", "enum": ["highest", "lowest"]}),
            "by": nullable({"type": "string", "enum": ["distance_km", "duration_minutes", "training_load", "average_hr", "pace_s_per_km",
                                                       "elevation_gain_m", "calories"]}),
            "x": nullable({"type": "string", "enum": list(METRICS)}), "y": nullable({"type": "string", "enum": list(METRICS)}),
            "lag_days": nullable({"type": "integer", "minimum": 0, "maximum": 3}),
            "tag": nullable(text), "period": nullable({"type": "string", "enum": ["week", "month"]}),
            "query": nullable({"type": "string", "maxLength": 120}),
            "unit": nullable({"type": "string", "enum": list(UNITS)}),
        },
        "required": ["tool"],
    }
    return {"type": "object",
            "properties": {"kind": {"type": "string", "enum": list(KINDS)},
                           "calls": {"type": "array", "items": call, "maxItems": MAX_CALLS}},
            "required": ["kind", "calls"]}


@dataclass
class Call:
    tool: str
    args: dict[str, Any]                                  # the tool's own arguments, validated
    slots: dict[str, Any] = field(default_factory=dict)   # the plan's fields as written: metric, window, stat, unit ...


@dataclass
class Plan:
    kind: str
    calls: list[Call]
    errors: list[str] = field(default_factory=list)  # calls that couldn't be turned into valid arguments


def parse(text: str) -> dict[str, Any]:
    """The plan object from the model's reply; tolerant of code fences or a sentence around the JSON."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in the plan")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("the plan is not an object")
    return data


WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")


def normalize_window(token: str | tuple[date, date] | None, today: date | None = None) -> str | tuple[date, date] | None:
    """Turn the plan's relative names into what the tools take, so a tiny model never does date arithmetic:
    "sunday" / "last_sunday" (the most recent one before today) and "3_days_ago" -> YYYY-MM-DD; "september" (the most
    recent September that has started) -> YYYY-MM; "last_8_weeks" -> last_56_days; "this_year" -> (1 Jan, today); "previous_7_days" -> the 7 days before the last 7.
    Anything else is passed through for the tool to check."""
    if not token or isinstance(token, tuple):  # already resolved
        return token or None
    today = today or clock.today()
    if m := _RANGE.fullmatch(str(token).strip()):  # "2026-10-25_to_2026-11-05"
        start, end = sorted((date.fromisoformat(m.group(1)), date.fromisoformat(m.group(2))))
        return (start, min(end, today))
    name = str(token).strip().lower().replace(" ", "_").replace("-", "_") if not re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", str(token).strip()) \
        else str(token).strip()
    name = name.removeprefix("on_")
    if (day := name.removeprefix("last_")) in WEEKDAYS:
        back = (today.weekday() - WEEKDAYS.index(day)) % 7 or 7
        return (today - timedelta(days=back)).isoformat()
    if (m := re.fullmatch(r"(\d+)_(\w+?)s_ago", name)) and m.group(2) in WEEKDAYS:  # "2_sundays_ago": the Sunday before last
        back = (today.weekday() - WEEKDAYS.index(m.group(2))) % 7 or 7
        return (today - timedelta(days=back + 7 * (int(m.group(1)) - 1))).isoformat()
    if name in ("last_weekend", "weekend", "the_weekend"):  # the Saturday and Sunday before today
        sunday = today - timedelta(days=(today.weekday() - 6) % 7 or 7)
        return (sunday - timedelta(days=1), sunday)
    if m := re.fullmatch(r"(\d+)_days?_ago", name):
        return (today - timedelta(days=int(m.group(1)))).isoformat()
    if (month := name.removeprefix("last_")) in MONTHS:
        number = MONTHS.index(month) + 1
        year = today.year if number <= today.month else today.year - 1
        return f"{year}-{number:02d}"
    if m := re.fullmatch(r"last_(\d+)_weeks?", name):
        return f"last_{7 * int(m.group(1))}_days"
    if m := re.fullmatch(r"last_(\d+)_months?", name):
        return f"last_{min(30 * int(m.group(1)), 366)}_days"
    if m := re.fullmatch(r"(?:previous|prior)_(\d+)_days?", name):  # the N days before the last N
        n = int(m.group(1))
        return (today - timedelta(days=2 * n - 1), today - timedelta(days=n))
    if name in ("this_year", "year_to_date"):
        return (date(today.year, 1, 1), today)
    if name in ("last_year", "past_year", "last_12_months"):
        return "last_365_days"
    if name in ("last_night", "tonight"):
        return "today"
    return name if name in ("today", "yesterday", "this_week", "last_week", "week_before_last", "this_month", "last_month") \
        or re.fullmatch(r"last_\d+_days?|\d{4}-\d{2}(-\d{2})?", name) else str(token)


def _window_slots(slots: dict[str, Any]) -> dict[str, Any]:
    """Normalise every window-like slot; a (start, end) pair becomes start/end (or a_/b_ dates for comparisons)."""
    out = dict(slots)
    for key in ("window", "day", "a_window", "b_window"):
        if key in out:
            out[key] = normalize_window(out[key])
    return out


def _first_day(window: str | tuple[date, date]) -> date:
    return window[0] if isinstance(window, tuple) else resolve_window(window, clock.today())[0]


def _tool_args(tool: str, slots: dict[str, Any]) -> dict[str, Any]:
    """Map the plan's slots onto ``tool``'s argument names, dropping what the tool doesn't take."""
    fields = TOOLS[tool].args.model_fields
    args = {k: v for k, v in slots.items() if k in fields and k not in _MAPPED and v is not None}
    slots = _window_slots(slots)
    for key, (lo, hi) in (("window", ("start", "end")), ("a_window", ("a_start", "a_end")), ("b_window", ("b_start", "b_end"))):
        if isinstance(slots.get(key), tuple):  # a span the window names can't express, e.g. this_year
            if lo in fields:
                args[lo], args[hi] = (d.isoformat() for d in slots[key])
                slots[key] = None
            else:
                slots[key] = f"last_{(slots[key][1] - slots[key][0]).days + 1}_days"
    window, day = slots.get("window"), slots.get("day")
    if "window" in fields and (window or day):
        args["window"] = window or day
    if "day" in fields and (day or window):
        args["day"] = day if day and len(str(day)) == 10 else _first_day(day or window).isoformat()
    if "week_start" in fields and window:
        args["week_start"] = _first_day(window).isoformat()
    if "days" in fields and window and tool != "tag_effect":
        start, end = resolve_window(window, clock.today())
        args["days"] = min(max((end - start).days + 1, 7), 365)
    for side in ("a_window", "b_window"):
        if side in fields and slots.get(side):
            args[side] = slots[side]
    if tool == "lookup_science" and not args.get("query"):
        args["query"] = " ".join(str(v) for v in (slots.get("metric"), slots.get("tag")) if v) or "sleep"
    if tool == "tag_effect" and "metric" not in args and slots.get("y"):
        args["metric"] = slots["y"]
    return args


# What get_day reports for one day; any other metric for one day is a one-day summarize_metric.
DAY_METRICS = frozenset({"sleep_score", "sleep_hours", "deep_sleep_hours", "rem_sleep_hours", "light_sleep_hours", "awake_hours", "hrv_ms",
                         "resting_hr", "stress", "body_battery", "body_battery_low", "steps", "floors", "active_calories_burned",
                         "step_km", "bedtime", "wake_time", "mood", "energy"})
_YEAR = re.compile(r"\b(19|20)\d{2}\b")
_RANGE = re.compile(r"(\d{4}-\d{2}-\d{2})_to_(\d{4}-\d{2}-\d{2})")


def _latest_year(token: Any, today: date) -> Any:
    """A date or month the user wrote without a year ("20 October") is the most recent one that has started; a small
    model can't be trusted to pick the year."""
    if isinstance(token, str) and (r := _RANGE.fullmatch(token.strip())):
        start, end = _latest_year(r.group(1), today), _latest_year(r.group(2), today)
        if start > end:  # "20 December to 5 January": the start is in the year before
            start = f"{int(start[:4]) - 1}{start[4:]}"
        return f"{start}_to_{end}"
    if not isinstance(token, str) or not (m := re.fullmatch(r"(\d{4})-(\d{2})(?:-(\d{2}))?", token.strip())):
        return token
    month, day = int(m.group(2)), int(m.group(3) or 1)
    for year in (today.year, today.year - 1):
        try:
            if date(year, month, day) <= today:
                return f"{year}-{month:02d}" + (f"-{day:02d}" if m.group(3) else "")
        except ValueError:  # 29 February
            continue
    return token


def calls_for(data: dict[str, Any], question: str = "") -> Plan:
    """Validate each call against its tool's argument model. Bad calls are reported, not raised. ``question`` is the
    user's own words, used to tell whether they named a year."""
    kind = data.get("kind") if data.get("kind") in KINDS else "data"
    calls, errors = [], []
    for raw in (data.get("calls") or [])[:MAX_CALLS]:
        if not isinstance(raw, dict) or raw.get("tool") not in PLAN_TOOLS:
            errors.append(f"unknown tool {raw.get('tool') if isinstance(raw, dict) else raw!r}")
            continue
        slots = {k: raw.get(k) for k in _CALL_FIELDS if raw.get(k) not in (None, "")}
        if isinstance(slots.get("sport"), str):
            sport = slots["sport"].strip()
            slots["sport"] = SPORTS.get(sport.lower(), sport[:1].upper() + sport[1:].lower()) if sport.lower() not in ("all", "any") else None
        if question and not _YEAR.search(question):
            for key in ("window", "day", "a_window", "b_window"):
                if key in slots:
                    slots[key] = _latest_year(slots[key], clock.today())
        tool = raw["tool"]
        if tool == "get_day" and slots.get("metric") and slots["metric"] not in DAY_METRICS:  # e.g. SpO2 on one day
            tool, slots["window"], slots["stat"] = "summarize_metric", slots.pop("day", None) or slots.get("window"), "avg"
        try:
            slots = _window_slots(slots)
            args = _tool_args(tool, slots)
            TOOLS[tool].args.model_validate(args)
        except (ValidationError, ValueError) as exc:
            detail = "; ".join(e["msg"] for e in exc.errors()[:2]) if isinstance(exc, ValidationError) else str(exc)
            errors.append(f"{tool}: {detail}")
            continue
        calls.append(Call(tool, args, {k: (None if isinstance(v, tuple) else v) for k, v in slots.items()}))
    return Plan(kind, calls, errors)
