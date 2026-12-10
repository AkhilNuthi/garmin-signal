"""Write the compact engine's answers from tool results, in code.

Every number in an answer is copied from a tool result or computed here from one (a unit conversion, a sum). Computed
values are handed back as ``derived`` so the grounding check can see them. Nothing here reaches a language model, so
free text in the data (notes, workout names) can't steer anything; it is still kept out of answers except tags.
English only for now; the wording lives in this module so it can move to message catalogues later.
"""
from __future__ import annotations

import re
import statistics
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from .. import clock
from ..agent.tools import resolve_window
from .plan import Call

# metric -> (label, unit suffix, decimals)
LABELS: dict[str, tuple[str, str, int]] = {
    "hrv_ms": ("HRV", " ms", 1), "hrv_weekly_avg": ("weekly HRV average", " ms", 1), "resting_hr": ("resting heart rate", " bpm", 1),
    "sleep_score": ("sleep score", "", 1), "sleep_hours": ("sleep", " h", 1), "bedtime": ("bedtime", "", 0), "wake_time": ("wake time", "", 0),
    "deep_sleep_hours": ("deep sleep", " h", 1), "rem_sleep_hours": ("REM sleep", " h", 1), "light_sleep_hours": ("light sleep", " h", 1),
    "awake_hours": ("time awake at night", " h", 1), "sleep_need_hours": ("sleep need", " h", 1),
    "body_battery": ("Body Battery high", "", 1), "body_battery_low": ("Body Battery low", "", 1),
    "body_battery_charged": ("Body Battery charged", "", 1), "body_battery_drained": ("Body Battery drained", "", 1),
    "stress": ("stress level", "", 1), "spo2": ("blood oxygen (SpO2)", "%", 1), "respiration": ("respiration", " breaths/min", 1),
    "vo2max": ("VO2 max", "", 1), "intensity_minutes": ("intensity minutes", " min", 0), "calories_burned": ("calories burned", " kcal", 0),
    "active_calories_burned": ("active calories", " kcal", 0), "floors": ("floors climbed", "", 1), "steps": ("step count", "", 0),
    "step_km": ("walking distance", " km", 1), "training_load": ("training load", "", 0), "active_minutes": ("training time", " min", 0),
    "activity_count": ("workouts", "", 0), "run_km": ("running distance", " km", 1), "distance_km": ("distance", " km", 1),
    "activity_avg_hr": ("workout heart rate", " bpm", 0), "pace_s_per_km": ("pace", " /km", 0), "mood": ("mood", "/5", 1),
    "energy": ("energy", "/5", 1),
}
WINDOW_NAMES = {"today": "today", "yesterday": "yesterday", "this_week": "this week", "last_week": "last week",
                "week_before_last": "the week before last", "this_month": "this month", "last_month": "last month"}
SPORT_NOUNS = {"run": "runs", "walk": "walks", "football": "football sessions", "badminton": "badminton sessions", "swim": "swims",
               "ride": "rides", "hike": "hikes", "strength": "strength sessions", "yoga": "yoga sessions"}
RACE_NAMES = {5000: "5K", 10000: "10K", 21097: "half marathon", 21098: "half marathon", 42195: "marathon"}
UNTRACKED = ("That isn't something your watch records in Signal, so I don't have data on it. I can help with sleep, HRV, resting "
             "heart rate, stress, Body Battery, steps, workouts and your journal.")
MEDICAL = ("I can't give medical advice or diagnose anything. If you're worried about your health or your medication, please talk "
           "to a doctor.")
OTHER = ("With the compact model I answer questions about your Garmin data and Signal's research library. For general questions, "
         "switch to the larger model or Claude in Settings > AI assistants.")
NOT_UNDERSTOOD = "I couldn't work out what to look up for that. Try naming a metric and a time, for example \"sleep score last week\"."


@dataclass
class Answer:
    lines: list[str] = field(default_factory=list)
    derived: list[float] = field(default_factory=list)  # numbers computed here rather than copied from a result

    def add(self, text: str) -> None:
        if text:
            self.lines.append(text)

    def keep(self, value: float | None) -> float | None:
        if value is not None:
            self.derived.append(value)
        return value

    @property
    def text(self) -> str:
        return "\n".join(self.lines).strip()


# --- formatting --------------------------------------------------------------------------------

def _num(value: float | None, decimals: int = 1) -> str:
    if value is None:
        return "-"
    if decimals == 0 or float(value).is_integer() and abs(value) >= 100:
        return f"{round(value):,}"
    return f"{value:,.{decimals}f}".rstrip("0").rstrip(".") if decimals else f"{value:,.0f}"


def clock_ms(seconds: float) -> str:
    s = round(seconds)
    return f"{s // 60}:{s % 60:02d}"


def value(metric: str, v: float | None, unit: str | None = None, ans: Answer | None = None) -> str:
    """``v`` of ``metric`` with its unit, converted when the question asked for another unit."""
    if v is None:
        return "-"
    label, suffix, decimals = LABELS.get(metric, (metric, "", 1))
    if metric == "pace_s_per_km":
        if unit in ("min_per_mi", "s_per_mi", "mi"):
            return f"{clock_ms(_keep(ans, v * 1.609344))} /mi"
        return f"{clock_ms(v)} /km"
    if unit == "mi" and suffix == " km":
        return f"{_num(_keep(ans, round(v / 1.609344, 2)), 2)} mi"
    if unit == "min" and suffix == " h":
        return f"{_num(_keep(ans, round(v * 60)), 0)} min"
    if unit == "h" and suffix == " min":
        return f"{_num(_keep(ans, round(v / 60, 1)), 1)} h"
    return f"{_num(v, decimals)}{suffix}"


def _keep(ans: Answer | None, v: float) -> float:
    if ans is not None:
        ans.keep(v)
    return v


def label(metric: str | None) -> str:
    return LABELS.get(metric or "", (metric or "value", "", 1))[0]


def day_text(d: date | str) -> str:
    d = date.fromisoformat(d) if isinstance(d, str) else d
    year = f" {d.year}" if d.year != clock.today().year else ""
    return f"{d:%a} {d.day} {d:%b}{year}"


def dates_text(start: date | str, end: date | str) -> str:
    start = date.fromisoformat(start) if isinstance(start, str) else start
    end = date.fromisoformat(end) if isinstance(end, str) else end
    if start == end:
        return day_text(start)
    year = f" {end.year}" if end.year != clock.today().year or start.year != end.year else ""
    return f"{start.day} {start:%b}–{end.day} {end:%b}{year}"


def when(window: str | None, start: date | str | None = None, end: date | str | None = None, ans: Answer | None = None) -> str:
    """"last week (10 Nov–16 Nov)", "in September 2026", "on Mon 16 Nov" for a window name and/or its dates."""
    if window and start is None:
        try:
            start, end = resolve_window(window, clock.today())
        except ValueError:
            return ""
    if start is None or end is None:
        return ""
    span = dates_text(start, end)
    name = (window or "").strip().lower()
    if name in WINDOW_NAMES:
        return f"{WINDOW_NAMES[name]} ({span})"
    if m := re.fullmatch(r"last_(\d+)_days?", name):
        if ans is not None:
            ans.keep(float(m.group(1)))
        return f"over the last {m.group(1)} days ({span})"
    if re.fullmatch(r"\d{4}-\d{2}", name):
        d = date.fromisoformat(name + "-01")
        return f"in {d:%B} {d.year}"
    return f"on {span}" if start == end or str(start) == str(end) else f"between {span}"


def sport_noun(sport: str | None) -> str:
    if not sport:
        return "workouts"
    return SPORT_NOUNS.get(sport.lower(), f"{sport} sessions")


def plural(count: int, noun: str) -> str:
    """"1 run", "3 runs", "1 football session"."""
    return f"{count} {noun[:-1] if count == 1 and noun.endswith('s') else noun}"


def _no_data(metric: str | None, start: Any, end: Any) -> str:
    return f"I don't have any {label(metric)} data for {dates_text(start, end)}."


# --- one renderer per tool ---------------------------------------------------------------------

def _summarize(call: Call, r: dict[str, Any], ans: Answer) -> None:
    metric, s = r["metric"], call.slots
    unit, stat = s.get("unit"), s.get("stat")
    span = when(s.get("window") or s.get("day"), r["start"], r["end"], ans)
    if "workouts" in r:  # a workout metric: lead with the sessions, not calendar days
        noun = sport_noun(r.get("sport") or ("Run" if metric == "run_km" else None))
        ans.add(f"You logged {plural(r['workouts'], noun)} {span}.")
        if not r["workouts"] or metric == "activity_count":
            return
        if metric in ("run_km", "distance_km", "training_load", "active_minutes"):
            per = r.get("per_workout") or {}
            text = f"Total {label(metric)}: {value(metric, r.get('total'), unit, ans)}"
            if metric == "active_minutes" and unit != "h" and r.get("total"):
                text += f" ({value(metric, r['total'], 'h', ans)})"
            if per:
                text += (f"; per workout {value(metric, per.get('mean'), unit, ans)} on average, longest/most "
                         f"{value(metric, per.get('max'), unit, ans)}") if metric != "training_load" else \
                        f"; {value(metric, per.get('mean'), unit, ans)} per workout on average"
            ans.add(text + ".")
            return
        ans.add(f"Average {label(metric)}: {value(metric, r.get('mean'), unit, ans)}.")
        return
    if not r.get("n"):
        ans.add(_no_data(metric, r["start"], r["end"]))
        return
    if metric in ("bedtime", "wake_time"):
        ans.add(f"Your average {label(metric)} {span} was {r['mean_clock']} (earliest {r['min_clock']}, latest {r['max_clock']}).")
        return
    n = f"{r['n']} days" if r["n"] != 1 else "1 day"
    if stat in ("max", "min"):
        key, word = (stat, "highest" if stat == "max" else "lowest")
        ans.add(f"Your {word} {label(metric)} {span} was {value(metric, r[key], unit, ans)} ({n} with data).")
    elif stat == "total" and r.get("total") is not None:
        ans.add(f"Your total {label(metric)} {span} was {value(metric, r['total'], unit, ans)}, "
                f"{value(metric, r['mean'], unit, ans)} a day on average.")
    else:
        ans.add(f"Your average {label(metric)} {span} was {value(metric, r['mean'], unit, ans)}"
                + (f", ranging from {value(metric, r['min'], unit, ans)} to {value(metric, r['max'], unit, ans)} over {n}."
                   if r["n"] > 1 else "."))
        if r.get("total") is not None and metric in ("steps", "floors", "intensity_minutes", "step_km") and r["n"] > 1:
            ans.add(f"That's {value(metric, r['total'], unit, ans)} in total.")


def _series(call: Call, r: dict[str, Any], ans: Answer) -> None:
    metric, rows, s = r["metric"], r.get("values") or [], call.slots
    args = call.args
    try:
        start, end = resolve_window(args["window"], clock.today()) if args.get("window") else (args.get("start"), args.get("end"))
    except ValueError:
        start = end = None
    if not rows:
        ans.add(_no_data(metric, start, end) if start else f"I don't have any {label(metric)} data for that time.")
        return
    show = (lambda row: row["clock"]) if "clock" in rows[0] else (lambda row: value(metric, row["value"], s.get("unit"), ans))
    if len(rows) == 1 or s.get("stat") == "latest":
        row = rows[-1]
        ans.add(f"Your {label(metric)} on {day_text(row['date'])} was {show(row)}.")
        return
    ans.add(f"Your {label(metric)} {when(s.get('window'), start, end, ans)}:")
    for row in rows[-14:]:
        ans.add(f"- {day_text(row['date'])}: {show(row)}")
    if "clock" not in rows[0]:
        mean = round(statistics.fmean(row["value"] for row in rows), 1)
        ans.add(f"Average: {value(metric, ans.keep(mean), s.get('unit'), ans)} over {len(rows)} days.")


def _compare(call: Call, r: dict[str, Any], ans: Answer) -> None:
    metric, a, b, s = r["metric"], r["a"], r["b"], call.slots
    unit = s.get("unit")
    a_when, b_when = when(s.get("a_window"), a["start"], a["end"]), when(s.get("b_window"), b["start"], b["end"])
    if a.get("mean") is None or b.get("mean") is None:
        missing = a if a.get("mean") is None else b
        ans.add(_no_data(metric, missing["start"], missing["end"]))
        return
    key = "total" if metric in ("training_load", "run_km", "distance_km", "active_minutes", "activity_count") and "total" in a else "mean"
    word = "total" if key == "total" else "average"
    ans.add(f"Your {word} {label(metric)} was {value(metric, a[key], unit, ans)} {a_when} and {value(metric, b[key], unit, ans)} {b_when}.")
    if key == "mean" and r.get("diff_b_minus_a") is not None:
        diff = r["diff_b_minus_a"]
        direction = "higher" if diff > 0 else "lower" if diff < 0 else "the same"
        pct = f" ({abs(r['pct_change_b_vs_a'])}%)" if r.get("pct_change_b_vs_a") else ""
        if diff:
            ans.add(f"So {b_when.split(' (')[0]} was {value(metric, abs(diff), unit, ans)}{pct} {direction}.")
        else:
            ans.add("They were the same.")
    elif key == "total":
        ans.add(f"Daily averages: {value(metric, a['mean'], unit, ans)} vs {value(metric, b['mean'], unit, ans)}.")


def _by_period(call: Call, r: dict[str, Any], ans: Answer) -> None:
    metric, periods = r["metric"], r.get("periods") or []
    if not periods:
        ans.add(f"I don't have any {label(metric)} data for that time.")
        return
    additive = any(p.get("total") is not None for p in periods)
    ans.add(f"Your {label(metric)} by {r['period']}{' (' + sport_noun(r['sport']) + ')' if r.get('sport') else ''}:")
    for p in periods:
        name = f"week of {day_text(p['period'])}" if r["period"] == "week" else date.fromisoformat(p["period"] + "-01").strftime("%B %Y")
        shown = value(metric, p.get("total") if additive else p.get("mean"), call.slots.get("unit"), ans)
        extra = f", {plural(p['workouts'], sport_noun(r.get('sport')))}" if p.get("workouts") is not None else ""
        ans.add(f"- {name}: {shown}{' total' if additive else ' average'}{extra}")


def _top_days(call: Call, r: dict[str, Any], ans: Answer) -> None:
    metric, top = r["metric"], r.get("top") or []
    if not top:
        ans.add(f"I don't have any {label(metric)} data for that time.")
        return
    word = "highest" if r["order"] == "highest" else "lowest"
    span = when(call.slots.get("window"), ans=ans)
    show = (lambda row: row["clock"]) if "clock" in top[0] else (lambda row: value(metric, row["value"], call.slots.get("unit"), ans))
    if len(top) == 1:
        ans.add(f"Your {word} {label(metric)} {span} was {show(top[0])}, on {day_text(top[0]['date'])}.")
        return
    ans.add(f"Your {word} {label(metric)} days {span}:")
    for row in top:
        ans.add(f"- {day_text(row['date'])}: {show(row)}")


_BY = {"distance_km": ("distance_km", "longest", "shortest"), "duration_minutes": ("active_minutes", "longest", "shortest"),
       "training_load": ("training_load", "hardest", "easiest"), "average_hr": ("activity_avg_hr", "highest-heart-rate", "lowest-heart-rate"),
       "pace_s_per_km": ("pace_s_per_km", "slowest", "fastest"), "elevation_gain_m": (None, "hilliest", "flattest"),
       "calories": (None, "highest-calorie", "lowest-calorie")}


def _activity_line(a: dict[str, Any], unit: str | None, ans: Answer) -> str:
    parts = [a.get("sport") or "Workout"]
    if a.get("distance_km") or a.get("distance_meters"):
        parts.append(value("distance_km", a.get("distance_km") or round(a["distance_meters"] / 1000, 2), unit, ans))
    if a.get("duration_minutes"):
        parts.append(f"{_num(a['duration_minutes'], 0)} min")
    if a.get("pace_s_per_km") and (a.get("distance_km") or a.get("distance_meters")):
        parts.append(value("pace_s_per_km", a["pace_s_per_km"], unit, ans))
    if a.get("average_hr"):
        parts.append(f"avg HR {a['average_hr']} bpm")
    if a.get("training_load"):
        parts.append(f"load {_num(a['training_load'], 0)}")
    return f"{day_text(a['start_date'])}: " + ", ".join(parts)


def _top_activities(call: Call, r: dict[str, Any], ans: Answer) -> None:
    top, by, unit = r.get("top") or [], r["by"], call.slots.get("unit")
    sport = call.args.get("sport")
    noun = sport_noun(sport)[:-1] if sport_noun(sport).endswith("s") else sport_noun(sport)
    span = when(call.slots.get("window"), ans=ans)
    if not top:
        ans.add(f"You logged no {sport_noun(sport)} {span}.")
        return
    metric, high, low = _BY.get(by, (None, "top", "bottom"))
    word = high if r["order"] == "highest" else low
    if by == "pace_s_per_km":
        word = "fastest" if r["order"] == "lowest" else "slowest"
    first = top[0]
    shown = value(metric, first.get(by), unit, ans) if metric else _num(first.get(by), 0) + (" m" if by == "elevation_gain_m" else " kcal")
    ans.add(f"Your {word} {noun} {span} was {shown}, on {day_text(first['start_date'])}.")
    ans.add(f"- {_activity_line(first, unit, ans)}")
    if len(top) > 1 and (call.args.get("n") or 1) > 1:
        ans.add("Next:")
        for a in top[1:]:
            ans.add(f"- {_activity_line(a, unit, ans)}")


def _activities(call: Call, r: dict[str, Any], ans: Answer) -> None:
    items, sport, unit = r.get("items") or [], call.args.get("sport"), call.slots.get("unit")
    span = when(call.args.get("window"), ans=ans)
    if not items:
        ans.add(f"You logged no {sport_noun(sport)} {span}.")
        if r.get("hint"):
            latest = re.search(r"\d{4}-\d{2}-\d{2}(?=;)", r["hint"])
            if latest:
                ans.add(f"The most recent one before that was on {day_text(latest.group(0))}.")
        return
    ans.add(f"You logged {plural(r['total'], sport_noun(sport))} {span}.")
    for a in items[:8]:
        ans.add(f"- {_activity_line(a, unit, ans)}")
    if len(items) > 8:
        ans.add(f"…and {len(items) - 8} more.")
    km = [a.get("distance_meters") or 0 for a in items]
    if len(items) > 1 and any(km) and r["total"] == len(items):
        total = round(sum(km) / 1000, 2)
        ans.add(f"Total distance: {value('distance_km', ans.keep(total), unit, ans)}.")
        minutes = sum(a.get("duration_minutes") or 0 for a in items)
        if minutes:
            ans.add(f"Total time: {_num(ans.keep(round(minutes / 60, 1)), 1)} h.")


_DAY_FIELDS: dict[str, Callable[[dict[str, Any]], Any]] = {
    "sleep_score": lambda w: (w.get("sleep") or {}).get("score"), "sleep_hours": lambda w: (w.get("sleep") or {}).get("total_hours"),
    "deep_sleep_hours": lambda w: (w.get("sleep") or {}).get("deep_hours"), "rem_sleep_hours": lambda w: (w.get("sleep") or {}).get("rem_hours"),
    "light_sleep_hours": lambda w: (w.get("sleep") or {}).get("light_hours"), "awake_hours": lambda w: (w.get("sleep") or {}).get("awake_hours"),
    "hrv_ms": lambda w: (w.get("hrv") or {}).get("value"), "resting_hr": lambda w: w.get("resting_hr"), "stress": lambda w: w.get("stress"),
    "body_battery": lambda w: (w.get("body_battery") or {}).get("high"), "body_battery_low": lambda w: (w.get("body_battery") or {}).get("low"),
    "steps": lambda w: (w.get("steps") or {}).get("value"), "floors": lambda w: w.get("floors_up"),
    "active_calories_burned": lambda w: w.get("calories_active"),
    "step_km": lambda w: round(((w.get("steps") or {}).get("distance_m") or 0) / 1000, 2) or None,
}
_STAGE_MINUTES = {"deep_sleep_hours": "deep_minutes", "rem_sleep_hours": "rem_minutes", "light_sleep_hours": "light_minutes",
                  "awake_hours": "awake_minutes", "sleep_hours": "total_minutes"}


def _day(call: Call, r: dict[str, Any], ans: Answer) -> None:
    if r.get("error"):
        ans.add(r["error"])
        return
    w, entry, metric, unit = r.get("wellness") or {}, r.get("entry") or {}, call.slots.get("metric"), call.slots.get("unit")
    day = day_text(r["date"])
    sleep = w.get("sleep") or {}
    if metric in ("mood", "energy"):
        v = entry.get(metric)
        ans.add(f"Your {metric} on {day} was {v}/5." if v is not None else f"I don't have a journal {metric} for {day}.")
    elif metric in ("bedtime", "wake_time"):
        v = sleep.get(metric)
        ans.add(f"Your {label(metric)} on {day} was {v}." if v else _no_data(metric, r["date"], r["date"]))
    elif metric in _DAY_FIELDS:
        v = _DAY_FIELDS[metric](w)
        if v is None:
            ans.add(_no_data(metric, r["date"], r["date"]))
        elif unit == "min" and metric in _STAGE_MINUTES:
            ans.add(f"Your {label(metric)} on {day} was {sleep.get(_STAGE_MINUTES[metric])} min.")
        else:
            text = f"Your {label(metric)} on {day} was {value(metric, v, unit, ans)}"
            if metric in _STAGE_MINUTES:
                text += f" ({sleep.get(_STAGE_MINUTES[metric])} min)"
            if metric == "steps" and (w.get("steps") or {}).get("goal"):
                st = w["steps"]
                text += f", {'over' if st.get('goal_met') else 'under'} your goal of {_num(st['goal'], 0)}"
            if metric == "hrv_ms" and (w.get("hrv") or {}).get("band_low"):
                text += f" (your normal range is {w['hrv']['band_low']}–{w['hrv']['band_high']} ms)"
            ans.add(text + ".")
    else:
        if not w and not r.get("activities") and not entry:
            ans.add(f"I don't have any data for {day}.")
            return
        ans.add(f"Here's {day}:")
        if sleep:
            ans.add(f"- Sleep: score {sleep.get('score')}, {sleep.get('total_hours')} h (deep {sleep.get('deep_hours')} h, "
                    f"REM {sleep.get('rem_hours')} h)")
        for key, name in (("hrv_ms", "HRV"), ("resting_hr", "Resting heart rate"), ("stress", "Stress"), ("body_battery", "Body Battery high"),
                          ("steps", "Steps")):
            if (v := _DAY_FIELDS[key](w)) is not None:
                ans.add(f"- {name}: {value(key, v, None, ans)}")
        if entry.get("mood") is not None:
            ans.add(f"- Journal: mood {entry['mood']}/5, energy {entry.get('energy')}/5"
                    + (f", tags: {', '.join(entry['tags'])}" if entry.get("tags") else ""))
    if metric is None or metric in ("activity_count", "training_load", "active_minutes", "distance_km", "run_km", "activity_avg_hr"):
        for a in r.get("activities") or []:
            a = {**a, "start_date": a.get("date") or r["date"]}
            ans.add(f"- {_activity_line(a, unit, ans)}")
    if metric in ("mood", "energy") and entry.get("tags"):
        ans.add(f"Tags that day: {', '.join(entry['tags'])}.")


def _today(call: Call, r: dict[str, Any], ans: Answer) -> None:
    metric, unit = call.slots.get("metric"), call.slots.get("unit")
    sleep, bb, steps = r.get("sleep") or {}, r.get("body_battery") or {}, r.get("steps") or {}
    picks = {"sleep_score": sleep.get("score"), "body_battery": bb.get("high"), "steps": steps.get("value"),
             "sleep_hours": ans.keep(round(sleep["seconds"] / 3600, 1)) if sleep.get("seconds") else None}
    if metric in picks and picks[metric] is not None:
        ans.add(f"Your {label(metric)} today is {value(metric, picks[metric], unit, ans)}.")
        return
    readiness = r.get("readiness") or {}
    ans.add(f"Today ({day_text(r['date'])}):")
    if readiness.get("score") is not None:
        ans.add(f"- Readiness: {readiness['score']} ({readiness.get('label')})")
    if sleep:
        ans.add(f"- Sleep: score {sleep.get('score')}, {value('sleep_hours', picks['sleep_hours'], None, ans)}")
    if bb:
        ans.add(f"- Body Battery: high {bb.get('high')}, low {bb.get('low')}")
    if steps:
        ans.add(f"- Steps: {_num(steps.get('value'), 0)} of {_num(steps.get('goal'), 0)}")
    if latest := r.get("latest_activity"):
        ans.add(f"- Latest workout: {_activity_line({**latest, 'start_date': latest.get('date')}, unit, ans)}")


def _recovery(call: Call, r: dict[str, Any], ans: Answer) -> None:
    avg, metric = r.get("averages") or {}, call.slots.get("metric")
    keys = {"hrv_ms": "hrv_ms", "sleep_hours": "sleep_hours", "sleep_score": "sleep_score", "resting_hr": "resting_hr", "stress": "stress",
            "respiration": "respiration", "spo2": "spo2", "body_battery": "bb_high"}
    span = f"over the last {r['days']} days"
    ans.keep(float(r["days"]))
    if metric in keys and avg.get(keys[metric]) is not None:
        ans.add(f"Your average {label(metric)} {span} was {value(metric, avg[keys[metric]], call.slots.get('unit'), ans)}.")
        return
    ans.add(f"Your averages {span}:")
    for metric_name, key in keys.items():
        if avg.get(key) is not None:
            ans.add(f"- {label(metric_name)[0].upper() + label(metric_name)[1:]}: {value(metric_name, avg[key], None, ans)}")
    current = (r.get("readiness") or {}).get("current") or {}
    if current.get("score") is not None:
        ans.add(f"Readiness now: {current['score']} ({current.get('label')}).")


def _training(call: Call, r: dict[str, Any], ans: Answer) -> None:
    metric = call.slots.get("metric")
    vo2 = [v for v in r.get("vo2max") or [] if isinstance(v, dict) and v.get("value") is not None]  # drop "_truncated" markers
    if metric == "vo2max" and vo2:
        last, first = vo2[-1], vo2[0]
        text = f"Your VO2 max is {last['value']} (latest reading {day_text(last['date'])})"
        if first["date"] != last["date"]:
            diff = ans.keep(round(last["value"] - first["value"], 1))
            text += f", {'up' if diff > 0 else 'down' if diff < 0 else 'unchanged'}" + (f" {abs(diff)}" if diff else "") + \
                    f" from {first['value']} on {day_text(first['date'])}"
        ans.add(text + ".")
        return
    k = r.get("kpis") or {}
    ans.keep(float(r["period_days"]))
    ans.add(f"Your training over the last {r['period_days']} days{' (' + r['sport'] + ')' if r.get('sport') else ''}:")
    ans.add(f"- {k.get('sessions')} sessions, {k.get('hours')} h, {k.get('run_km')} km run")
    ans.add(f"- Average weekly load: {k.get('avg_weekly_load')}")
    acwr = (r.get("load") or {}).get("acwr") or {}
    if acwr.get("available"):
        ans.add(f"- Acute:chronic load ratio {acwr['ratio']} ({acwr.get('label')})")
    if vo2:
        ans.add(f"- VO2 max: {vo2[-1]['value']}")
    for sport in (r.get("sports") or [])[:4]:
        ans.add(f"- {sport['sport']}: {sport['sessions']} sessions, {sport['hours']} h" + (f", {sport['km']} km" if sport.get("km") else ""))


def _correlate(call: Call, r: dict[str, Any], ans: Answer) -> None:
    ans.add(f"{label(r['x'])[0].upper() + label(r['x'])[1:]} and {label(r['y'])}"
            + (f" {r['lag_days']} day{'s' if r['lag_days'] != 1 else ''} later" if r.get("lag_days") else "") + ":")
    ans.add(r.get("summary") or f"Not enough paired days to tell ({r.get('n_pairs', 0)}).")
    if r.get("caution"):
        ans.add(r["caution"])
    ans.add("This shows an association, not proof that one causes the other.")


def _tag_effect(call: Call, r: dict[str, Any], ans: Answer) -> None:
    metric, tag = r["metric"], r["tag"]
    after, other = r.get("after_tag") or {}, r.get("other_days") or {}
    if not r.get("tagged_days"):
        ans.add(f"I couldn't find any journal days tagged \"{tag}\".")
        return
    lead = "On days you tagged" if r.get("lag_days") == 0 else "On days after you tagged"
    ans.add(f"{lead} \"{tag}\" ({r['tagged_days']} tagged day{'s' if r['tagged_days'] != 1 else ''}), your {label(metric)} averaged {value(metric, after.get('mean'), None, ans)}, "
            f"compared with {value(metric, other.get('mean'), None, ans)} on other days.")
    if r.get("diff") is not None and r.get("diff_ci95"):
        ans.add(f"Difference: {r['diff']} (95% CI {r['diff_ci95'][0]} to {r['diff_ci95'][1]}); evidence: {r.get('evidence')}.")
    if r.get("caution"):
        ans.add(r["caution"])
    ans.add("This is an association, not proof of cause.")


def _journal(call: Call, r: dict[str, Any], ans: Answer) -> None:
    entries, tag = r.get("entries") or [], call.args.get("tag")
    span = when(call.args.get("window"), ans=ans)
    ans.add(f"You have {r['count']} journal entr{'y' if r['count'] == 1 else 'ies'}{' tagged \"' + tag + '\"' if tag else ''} {span}.")
    for key in ("mood", "energy"):
        values = [e[key] for e in entries if e.get(key) is not None]
        if values:
            ans.add(f"Average {key}: {_num(ans.keep(round(statistics.fmean(values), 1)), 1)}/5.")
    for e in entries[-5:]:
        bits = [f"mood {e['mood']}/5" if e.get("mood") is not None else "", f"energy {e['energy']}/5" if e.get("energy") is not None else "",
                f"tags: {', '.join(e['tags'])}" if e.get("tags") else ""]
        ans.add(f"- {day_text(e['date'])}: " + ", ".join(b for b in bits if b))


def _races(call: Call, r: dict[str, Any], ans: Answer) -> None:
    best = r.get("best_by_distance") or []
    if not best:
        ans.add("You haven't logged any race results or time trials in Signal yet.")
        return
    ans.add("Your best logged times:")
    for item in best:
        name = RACE_NAMES.get(item.get("distance_meters") or 0) or f"{_num(item['distance_meters'] / 1000, 1)} km"
        ans.add(f"- {name}: {item.get('time')} ({item.get('pace_per_km')} /km), {item.get('label') or 'result'} on {day_text(item['event_date'])}")


def _journey(call: Call, r: dict[str, Any], ans: Answer) -> None:
    totals, earth, nxt = r.get("totals") or {}, r.get("earth") or {}, r.get("next_milestone") or {}
    if not totals.get("steps"):
        ans.add("I don't have any step data for your journey yet.")
        return
    ans.add(f"Since {day_text(r['start_date'])} you've walked {_num(totals['steps'], 0)} steps, about "
            f"{_num(totals.get('distance_m', 0) / 1000, 1)} km: {_num(earth.get('progress', 0) * 100, 1)}% of the way around the Earth.")
    if nxt:
        ans.add(f"Next milestone: {nxt.get('name')}, {_num(nxt.get('remaining_steps'), 0)} steps to go"
                + (f" (expected around {day_text(nxt['eta'])})." if nxt.get("eta") else "."))


def _achievements(call: Call, r: dict[str, Any], ans: Answer) -> None:
    streaks = r.get("streaks") or {}
    earned = [b for b in r.get("badges") or [] if b.get("earned")]
    ans.add(f"You've earned {r.get('earned_count', len(earned))} badges" + (": " + ", ".join(b["title"] for b in earned[:8]) if earned else "") + ".")
    names = {"step_goal": "Step goal", "active_days": "Active days", "journal": "Journal"}
    for key, s in streaks.items():
        ans.add(f"- {names.get(key, key)} streak: {s.get('current')} now, longest {s.get('longest')}")


def _weather(call: Call, r: dict[str, Any], ans: Answer) -> None:
    items = [a for a in r.get("activities") or [] if a.get("conditions")]
    if not items:
        ans.add("I don't have weather data for your workouts: switch on Weather context in Settings and set a home city.")
        return
    ans.add("Recent outdoor workouts and the heat:")
    for a in items[-6:]:
        c = a["conditions"]
        ans.add(f"- {day_text(a['start_date'])} {a.get('sport')}: {c.get('temperature_c', '-')} °C, dew point {c.get('dew_point_c', '-')} °C, "
                f"expected heat slowdown {a.get('heat_penalty_pct')}%")


def _heat(call: Call, r: dict[str, Any], ans: Answer) -> None:
    if r.get("effect_pct_per_5c") is None:
        ans.add("There isn't enough evidence yet to estimate your heat sensitivity.")
        return
    ci = r.get("ci95") or []
    ans.add(f"Your running efficiency changes by {r['effect_pct_per_5c']}% for every 5 °C higher dew point"
            + (f" (95% CI {ci[0]} to {ci[1]})" if len(ci) == 2 else "") + f", estimated from {r.get('n')} runs.")


def _weekly(call: Call, r: dict[str, Any], ans: Answer) -> None:
    if r.get("error"):
        ans.add(r["error"])
        return
    f = r.get("facts") or {}
    t, rec, steps = f.get("training") or {}, f.get("recovery") or {}, f.get("steps") or {}
    ans.add(f"Week of {dates_text(f.get('week_start'), f.get('week_end'))}:")
    if t:
        ans.add(f"- Training: {t.get('sessions')} sessions, {t.get('minutes')} min, {t.get('km')} km, load {t.get('load')}")
    if rec:
        ans.add(f"- Sleep score {rec.get('sleep_score_avg')}, {rec.get('sleep_hours_avg')} h a night; HRV {rec.get('hrv_avg_ms')} ms "
                f"(normal {rec.get('hrv_baseline_ms')}); resting HR {rec.get('resting_hr_avg')} bpm")
    if steps.get("avg_per_day") is not None:
        ans.add(f"- Steps: {_num(steps['avg_per_day'], 0)} a day")


def _forecasts(call: Call, r: dict[str, Any], ans: Answer) -> None:
    items = r.get("items") or []
    if not items:
        ans.add("There are no forecasts yet. Switch on Signal ML in Settings to get them.")
        return
    ans.add("Forecasts from Signal ML:")
    for p in items[:6]:
        ans.add(f"- {p.get('target')} on {day_text(p['target_date'])}: {p.get('point')} (likely {p.get('lo')}–{p.get('hi')})")


def _science(call: Call, r: dict[str, Any], ans: Answer) -> None:
    results = r.get("results") or []
    if not results:
        ans.add("Signal's research library has nothing vetted on that yet, so I won't guess.")
        return
    ans.add("From Signal's research library:")
    for e in results:
        cite = (e.get("source") or {}).get("citation", "")
        short = re.match(r"([^.]+?\bet al\b|[^.,]+)", cite)
        year = re.search(r"(19|20)\d{2}", cite)
        ref = f" ({short.group(1)}, {year.group(0)})" if short and year else ""
        ans.add(f"- **{e.get('topic')}**: {e.get('claim')} Evidence: {e.get('evidence')}{ref}.")
    ans.add("Population research describes groups, not you; your own data is the better guide.")


def _activity(call: Call, r: dict[str, Any], ans: Answer) -> None:
    ans.add(_activity_line(r, call.slots.get("unit"), ans))
    if r.get("weather"):
        w = r["weather"]
        ans.add(f"Weather: {w.get('temperature_c', '-')} °C, dew point {w.get('dew_point_c', '-')} °C.")


RENDERERS: dict[str, Callable[[Call, dict[str, Any], Answer], None]] = {
    "get_activity": _activity,
    "summarize_metric": _summarize, "get_daily_series": _series, "compare_periods": _compare, "metric_by_period": _by_period,
    "top_days": _top_days, "top_activities": _top_activities, "list_activities": _activities, "get_day": _day, "get_today": _today,
    "get_recovery": _recovery, "get_training": _training, "correlate": _correlate, "tag_effect": _tag_effect,
    "get_journal_entries": _journal, "get_race_results": _races, "get_journey": _journey, "get_achievements": _achievements,
    "get_activity_weather": _weather, "get_heat_sensitivity": _heat, "get_weekly_report": _weekly, "get_forecasts": _forecasts,
    "lookup_science": _science,
}


def render(call: Call, result: dict[str, Any], ans: Answer) -> None:
    """Add ``call``'s answer to ``ans``. A result with an error says so plainly."""
    if result.get("error") and call.tool not in ("get_day", "get_weekly_report"):
        ans.add(f"I couldn't look that up: {result['error']}")
        return
    renderer = RENDERERS.get(call.tool)
    if renderer is None:
        ans.add("I looked that up but can't summarise it yet.")
        return
    before = (len(ans.lines), len(ans.derived))
    try:
        renderer(call, result, ans)
    except (KeyError, TypeError, ValueError, IndexError, ZeroDivisionError):  # an unexpected result shape must not end the answer
        del ans.lines[before[0]:], ans.derived[before[1]:]
        ans.add("I looked that up but couldn't write the answer from it.")
