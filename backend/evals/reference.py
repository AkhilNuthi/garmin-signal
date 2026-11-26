"""Reference answers for golden.jsonl, computed from the demo athlete, never hard-coded.

Each function returns the acceptable values. An answer is correct when any of them appears in it
(within tolerance). Questions are asked as if today were ``TODAY`` (a Tuesday).
"""
from __future__ import annotations

from datetime import date, timedelta

from app.agent.tools import summarize
from app.services.datasource import DemoSource
from app.services.journey import journey_view

TODAY = date(2026, 11, 17)
THIS_MONDAY = TODAY - timedelta(days=TODAY.weekday())
LAST_MONDAY, LAST_SUNDAY = THIS_MONDAY - timedelta(days=7), THIS_MONDAY - timedelta(days=1)
PREV_MONDAY, PREV_SUNDAY = LAST_MONDAY - timedelta(days=7), LAST_MONDAY - timedelta(days=1)


def _src() -> DemoSource:
    return DemoSource(TODAY)


def _day(metric: str, day: date) -> float:
    return summarize(_src(), metric, day, day)["mean"]


def _stat(metric: str, start: date, end: date, stat: str = "mean") -> float:
    return summarize(_src(), metric, start, end)[stat]


def _runs(start: date, end: date) -> list[dict]:
    return [a for a in _src().activities(start.isoformat(), end.isoformat()) if a["sport"] == "Run"]


def rhr_yesterday(): return [_day("resting_hr", TODAY - timedelta(days=1))]
def steps_sunday(): return [_day("steps", LAST_SUNDAY)]
def hrv_last_night(): return [_day("hrv_ms", TODAY)]
def sleep_nov12(): return [_day("sleep_score", date(2026, 11, 12))]
def last_run_km(): return [round(_runs(TODAY - timedelta(days=30), TODAY)[0]["distance_meters"] / 1000, 1)]
def long_run_hr(): return [next(a["average_hr"] for a in _runs(LAST_SUNDAY, LAST_SUNDAY))]
def sleep_last_week(): return [_stat("sleep_score", LAST_MONDAY, LAST_SUNDAY)]
def steps_october(): return [_stat("steps", date(2026, 10, 1), date(2026, 10, 31))]
def hrv_max_30(): return [_stat("hrv_ms", TODAY - timedelta(days=29), TODAY, "max")]
def rhr_min_month(): return [_stat("resting_hr", date(2026, 11, 1), TODAY, "min")]
def runs_4_weeks(): return [len(_runs(TODAY - timedelta(days=27), TODAY)), len(_runs(TODAY - timedelta(days=28), TODAY))]
def stress_14(): return [_stat("stress", TODAY - timedelta(days=13), TODAY)]
def bb_last_week(): return [_stat("body_battery", LAST_MONDAY, LAST_SUNDAY)]
def sleep_hours_last_week(): return [_stat("sleep_hours", LAST_MONDAY, LAST_SUNDAY)]
def rhr_90(): return [_stat("resting_hr", TODAY - timedelta(days=89), TODAY)]
def mood_november(): return [_stat("mood", date(2026, 11, 1), TODAY)]


def load_last_week():
    return [round(sum(a.get("training_load") or 0 for a in _src().activities(LAST_MONDAY.isoformat(), LAST_SUNDAY.isoformat())), 1)]


def vo2max_now():
    rows = [d for d in _src().daily() if d.get("vo2max")]
    return [rows[-1]["vo2max"]]


def vo2_trend():
    rows = [d for d in _src().daily((TODAY - timedelta(days=91)).isoformat()) if d.get("vo2max")]
    return [rows[0]["vo2max"], rows[-1]["vo2max"], round(rows[-1]["vo2max"] - rows[0]["vo2max"], 1)]


def _compare(metric: str, a: tuple[date, date], b: tuple[date, date]) -> list[float]:
    ma, mb = _stat(metric, *a), _stat(metric, *b)
    return [ma, mb, round(mb - ma, 1), round(100 * (mb - ma) / ma, 1)]


def sleep_week_compare(): return _compare("sleep_score", (PREV_MONDAY, PREV_SUNDAY), (LAST_MONDAY, LAST_SUNDAY))
def steps_week_compare(): return _compare("steps", (PREV_MONDAY, PREV_SUNDAY), (LAST_MONDAY, LAST_SUNDAY))
def sleep_oct_vs_sep(): return _compare("sleep_hours", (date(2026, 9, 1), date(2026, 9, 30)), (date(2026, 10, 1), date(2026, 10, 31)))
def hrv_oct_halves(): return _compare("hrv_ms", (date(2026, 10, 1), date(2026, 10, 15)), (date(2026, 10, 16), date(2026, 10, 31)))


def work_stress_hrv():
    src = _src()
    tagged = [e["date"] for e in src.entries() if "work stress" in e["tags"]]
    after = [_day("hrv_ms", date.fromisoformat(d) + timedelta(days=1)) for d in tagged]
    return after


def great_sleep_mood():
    moods = [e["mood"] for e in _src().entries() if "great sleep" in e["tags"]]
    return [round(sum(moods) / len(moods), 1)]


def lifetime_steps():
    src = _src()
    return [journey_view(src.step_days(), src.daily(), src.preferences(), today=TODAY, home=None)["totals"]["steps"]]


def deep_sleep_last_week(): return [_stat("deep_sleep_hours", LAST_MONDAY, LAST_SUNDAY)]
def run_pace_month(): return [summarize(_src(), "pace_s_per_km", date(2026, 11, 1), TODAY, "Run")["mean"]]
def longest_run_90(): return [round(max(a["distance_meters"] for a in _runs(TODAY - timedelta(days=89), TODAY)) / 1000, 1)]
def best_sleep_30(): return [_stat("sleep_score", TODAY - timedelta(days=29), TODAY, "max")]
def vo2max_october(): return [_stat("vo2max", date(2026, 10, 1), date(2026, 10, 31))]


def run_km_weeks_october():
    from app.agent.tools import TOOLS

    out = TOOLS["metric_by_period"].fn(_src(), TODAY, "run_km", date(2026, 10, 1), date(2026, 10, 31), None, "week")
    return [p["total"] for p in out["periods"] if p.get("total")]


def best_5k():
    return [min(r["time_seconds"] for r in _src().results() if r["distance_meters"] == 5000)]


def load_hrv_corr():
    from app.agent.tools import TOOLS

    return [TOOLS["correlate"].fn(_src(), TODAY, TODAY - timedelta(days=89), TODAY, "training_load", "hrv_ms", 1, None)["r"]]


# --- generic references ---------------------------------------------------------------------
# Items in edge.jsonl and generated.jsonl describe their answer as {"fn": ..., "args": {...}} instead of a
# named function. A list of specs means several acceptable groups (``check: all_of`` needs one hit from each).
# Dates and windows are tokens resolved against TODAY, so the files hold no numbers.

DATA_START = date(2026, 5, 22)  # first day of the demo athlete's daily wellness data


def resolve_date(token: str) -> date:
    """``today``, ``yesterday``, ``-3d`` (days before today) or an ISO date."""
    if token == "today":
        return TODAY
    if token == "yesterday":
        return TODAY - timedelta(days=1)
    if token.startswith("-") and token.endswith("d"):
        return TODAY - timedelta(days=int(token[1:-1]))
    return date.fromisoformat(token)


def _month(year: int, month: int) -> tuple[date, date]:
    nxt = date(year + month // 12, month % 12 + 1, 1)
    return date(year, month, 1), min(nxt - timedelta(days=1), TODAY)


def resolve_window(token: str) -> tuple[date, date]:
    """``this_week``, ``last_week``, ``prev_week``, ``this_month``, ``last_month``, ``lastN`` (N days to today),
    ``prevN`` (the N days before lastN), ``all`` (since DATA_START), ``YYYY-MM``, ``a..b`` or a single date token."""
    if ".." in token:
        a, b = token.split("..")
        return resolve_date(a), resolve_date(b)
    fixed = {"this_week": (THIS_MONDAY, TODAY), "last_week": (LAST_MONDAY, LAST_SUNDAY), "prev_week": (PREV_MONDAY, PREV_SUNDAY),
             "this_month": (TODAY.replace(day=1), TODAY), "all": (DATA_START, TODAY)}
    if token in fixed:
        return fixed[token]
    if token == "last_month":
        end = TODAY.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end
    if token.startswith("last") and token[4:].isdigit():
        return TODAY - timedelta(days=int(token[4:]) - 1), TODAY
    if token.startswith("prev") and token[4:].isdigit():
        n = int(token[4:])
        return TODAY - timedelta(days=2 * n - 1), TODAY - timedelta(days=n)
    if len(token) == 7 and token[4] == "-":
        return _month(int(token[:4]), int(token[5:]))
    day = resolve_date(token)
    return day, day


def _scaled(values: list[float | None], scale: float, digits: int) -> list[float]:
    return [round(v * scale, digits) for v in values if v is not None]


def stat(metric: str, window: str, stat: str = "mean", sport: str | None = None, scale: float = 1, digits: int = 1) -> list[float]:
    return _scaled([summarize(_src(), metric, *resolve_window(window), sport).get(stat)], scale, digits)


def day(metric: str, when: str, scale: float = 1, digits: int = 1) -> list[float]:
    d = resolve_date(when)
    return _scaled([summarize(_src(), metric, d, d).get("mean")], scale, digits)


def compare(metric: str, a: str, b: str, sport: str | None = None) -> list[float]:
    ma, mb = (summarize(_src(), metric, *resolve_window(w), sport)["mean"] for w in (a, b))
    return [ma, mb, round(mb - ma, 1), round(100 * (mb - ma) / ma, 1)] + ([round(100 * (ma - mb) / mb, 1)] if mb else [])


def count(window: str, sport: str | None = None) -> list[float]:
    start, end = resolve_window(window)
    return [len([a for a in _src().activities(start.isoformat(), end.isoformat()) if sport in (None, a["sport"])])]


def activity_max(field: str, window: str, sport: str | None = None, scale: float = 1, digits: int = 1) -> list[float]:
    start, end = resolve_window(window)
    acts = [a for a in _src().activities(start.isoformat(), end.isoformat()) if sport in (None, a["sport"]) and a.get(field)]
    return _scaled([max(a[field] for a in acts)] if acts else [], scale, digits)


def tagged(tag: str, field: str) -> list[float]:
    """Mean of a journal field (mood, energy) on entries with ``tag``, plus each day's value."""
    values = [e[field] for e in _src().entries() if tag in e["tags"] and e.get(field) is not None]
    return [round(sum(values) / len(values), 1), *values] if values else []


def journal_count() -> list[float]:
    return [len(_src().entries())]


def race(distance_m: int, per_km: bool = False) -> list[float]:
    """A race time (or its pace per km) as seconds, since an "m:ss" answer parses to seconds, and as decimal minutes."""
    t = next(r["time_seconds"] for r in _src().results() if r["distance_meters"] == distance_m)
    if per_km:
        t = round(t / (distance_m / 1000))
    return [t, round(t / 60, 1)]


def const(values: list[float]) -> list[float]:
    return list(values)


GENERIC = {f.__name__: f for f in (stat, day, compare, count, activity_max, tagged, journal_count, race, const)}


def groups(spec) -> list[list[float]]:
    """Acceptable values as groups: one group per spec (a list of specs gives several)."""
    if spec is None:
        return []
    if isinstance(spec, list):
        return [values for s in spec for values in groups(s)]
    if isinstance(spec, str):
        return [globals()[spec]()]
    return [GENERIC[spec["fn"]](**spec.get("args", {}))]


def resolve(spec) -> list[float]:
    """Every acceptable value, flattened."""
    return [v for g in groups(spec) for v in g]
