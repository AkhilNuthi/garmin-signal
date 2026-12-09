import json
import statistics
from datetime import date
from typing import get_args

import pytest
from pydantic import ValidationError

from app import demo
from app.agent.tools import TOOLS, Metric, compact, run_tool

WEEK = {"start": "2026-11-10", "end": "2026-11-16"}
SAMPLE_ARGS = {
    "list_activities": WEEK, "get_journal_entries": WEEK,
    "get_daily_series": {**WEEK, "metric": "hrv_ms"}, "summarize_metric": {**WEEK, "metric": "steps"},
    "compare_periods": {"metric": "sleep_score", "a_start": "2026-11-03", "a_end": "2026-11-09", "b_start": "2026-11-10", "b_end": "2026-11-16"},
    "tag_effect": {"tag": "tired", "metric": "hrv_ms"}, "get_day": {"day": "2026-11-10"},
    "metric_by_period": {"start": "2026-09-01", "end": "2026-11-16", "metric": "run_km", "period": "month"},
    "top_days": {**WEEK, "metric": "sleep_score"}, "top_activities": {"start": "2026-08-01", "end": "2026-11-16", "by": "distance_km"},
    "correlate": {"start": "2026-08-01", "end": "2026-11-16", "x": "training_load", "y": "hrv_ms", "lag_days": 1},
    "get_activity": {"activity_id": "missing"}, "convert": {"value": 10, "from_unit": "km", "to_unit": "mi"},
    "lookup_science": {"query": "alcohol hrv"},
}


def _keys(obj):
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield key
            yield from _keys(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from _keys(value)


@pytest.mark.parametrize("name", sorted(TOOLS))
@pytest.mark.parametrize("mode", ["demo", "live"])
def test_every_tool_runs_and_returns_private_safe_json(frozen_today, name, mode):
    out = run_tool(name, SAMPLE_ARGS.get(name, {}), mode)
    json.dumps(out)
    keys = set(_keys(out))
    assert not keys & {"raw", "raw_json", "lat", "lon"}
    assert not any("latitude" in k.lower() or "longitude" in k.lower() for k in keys)


def test_summarize_metric_matches_a_hand_computed_mean(frozen_today):
    steps = [r["steps"] for r in demo.dataset(frozen_today).step_days if "2026-11-10" <= r["step_date"] <= "2026-11-16"]
    out = run_tool("summarize_metric", {**WEEK, "metric": "steps"}, "demo")
    assert out["n"] == 7 and out["mean"] == round(statistics.fmean(steps), 1) and out["max"] == max(steps)


def test_compare_periods_reports_difference_and_percent(frozen_today):
    out = run_tool("compare_periods", SAMPLE_ARGS["compare_periods"], "demo")
    assert out["diff_b_minus_a"] == round(out["b"]["mean"] - out["a"]["mean"], 1)
    assert out["pct_change_b_vs_a"] is not None


@pytest.mark.parametrize("args", [
    {"start": "2026-11-16", "end": "2026-11-10", "metric": "steps"},        # reversed
    {"start": "2024-01-01", "end": "2026-11-16", "metric": "steps"},        # longer than a year
    {"start": "2026-11-10", "end": "2026-11-16", "metric": "blood_sugar"},  # unknown metric
    {"start": "2026-11-10", "end": "2026-11-16", "metric": "steps", "extra": 1},
])
def test_bad_arguments_are_rejected(frozen_today, args):
    with pytest.raises(ValidationError):
        run_tool("summarize_metric", args, "demo")


def test_unknown_tool_raises_key_error(frozen_today):
    with pytest.raises(KeyError):
        run_tool("delete_everything", {}, "demo")


def test_future_day_is_refused(frozen_today):
    assert "error" in run_tool("get_day", {"day": date(2026, 12, 1).isoformat()}, "demo")


def test_compact_drops_private_keys_and_truncates_lists():
    rows = [{"date": f"2026-01-{d:02d}", "value": d, "raw": {}, "startLatitude": 1.0} for d in range(1, 31)]
    out = compact({"rows": rows, "raw_json": "x", "home": {"lat": 1, "lon": 2, "name": "X"}}, max_list=10)
    assert out["home"] == {"name": "X"} and "raw_json" not in out
    assert len(out["rows"]) == 11 and out["rows"][-1] == {"_truncated": 20}
    assert out["rows"][0]["date"] == "2026-01-21"  # ascending dated lists keep the most recent
    assert set(out["rows"][0]) == {"date", "value"}


@pytest.mark.parametrize("metric", sorted(get_args(Metric)))
def test_every_metric_has_a_series(frozen_today, metric):
    out = run_tool("summarize_metric", {"start": "2026-10-01", "end": "2026-11-16", "metric": metric}, "demo")
    assert out.get("n", out.get("days")) > 0, metric


@pytest.mark.parametrize("args,sport", [({"metric": "run_km"}, "Run"), ({"metric": "activity_count", "sport": "Football"}, "Football"),
                                        ({"metric": "training_load"}, None)])
def test_workout_summaries_count_sessions_not_days(frozen_today, args, sport):
    acts = [a for a in demo.dataset(frozen_today).activities if "2026-09-01" <= a["start_date"] <= "2026-09-30" and sport in (None, a["sport"])]
    out = run_tool("summarize_metric", {**args, "window": "2026-09"}, "demo")
    assert out["workouts"] == len(acts) and out["days"] == 30 and "n" not in out


def test_distance_summaries_give_per_workout_stats_next_to_per_day_ones(frozen_today):
    runs = [a["distance_meters"] / 1000 for a in demo.dataset(frozen_today).activities
            if "2026-09-01" <= a["start_date"] <= "2026-09-30" and a["sport"] == "Run" and a.get("distance_meters")]
    out = run_tool("summarize_metric", {"metric": "run_km", "window": "2026-09"}, "demo")
    assert out["min"] == 0 and "per calendar day" in out["stats_are"]  # rest days count as 0 in the per-day stats
    assert out["per_workout"] == {"mean": round(statistics.fmean(runs), 1), "min": round(min(runs), 1), "max": round(max(runs), 1)}
    assert "per_workout" not in run_tool("summarize_metric", {"metric": "activity_count", "window": "2026-09"}, "demo")


def test_metric_by_period_weeks_add_up_to_the_total(frozen_today):
    rng = {"start": "2026-10-05", "end": "2026-11-15", "metric": "distance_km"}
    weeks = run_tool("metric_by_period", {**rng, "period": "week"}, "demo")["periods"]
    assert len(weeks) == 6 and all(w["period"] >= "2026-10-05" for w in weeks)
    assert sum(w["total"] for w in weeks) == pytest.approx(run_tool("summarize_metric", rng, "demo")["total"], abs=0.3)


def test_sport_filter_only_counts_that_sport(frozen_today):
    rng = {"start": "2026-08-01", "end": "2026-11-16"}
    runs = run_tool("summarize_metric", {**rng, "metric": "distance_km", "sport": "Run"}, "demo")["total"]
    assert runs == run_tool("summarize_metric", {**rng, "metric": "run_km"}, "demo")["total"]
    assert runs < run_tool("summarize_metric", {**rng, "metric": "distance_km"}, "demo")["total"]


def test_top_activities_finds_the_longest_run(frozen_today):
    rng = {"start": "2026-08-01", "end": "2026-11-16"}
    longest = max(a["distance_meters"] for a in demo.dataset(frozen_today).activities
                  if a["sport"] == "Run" and rng["start"] <= a["start_date"] <= rng["end"])
    top = run_tool("top_activities", {**rng, "by": "distance_km", "sport": "Run", "n": 1}, "demo")["top"]
    assert top[0]["distance_meters"] == longest and top[0]["sport"] == "Run"


def test_correlate_a_metric_with_itself_is_one(frozen_today):
    out = run_tool("correlate", {"start": "2026-08-01", "end": "2026-11-16", "x": "hrv_ms", "y": "hrv_ms"}, "demo")
    assert out["r"] == 1.0 and out["strength"] == "strong" and out["n_pairs"] >= 20


def test_get_activity_returns_one_workout(frozen_today):
    activity = next(a for a in demo.dataset(frozen_today).activities if a["sport"] == "Run")
    out = run_tool("get_activity", {"activity_id": str(activity["activity_id"])}, "demo")
    assert out["activity_id"] == activity["activity_id"] and out["distance_km"] > 0
    assert "error" in run_tool("get_activity", {"activity_id": "missing"}, "demo")


def test_race_results_pick_the_best_time_per_distance(frozen_today):
    out = run_tool("get_race_results", {}, "demo")
    assert out["results"] and len(out["best_by_distance"]) == len({r["distance_meters"] for r in out["results"]})
    assert out["results"][0]["time"].count(":") >= 1


@pytest.mark.parametrize("window,expected", [
    ("last_week", ("2026-11-09", "2026-11-15")), ("week_before_last", ("2026-11-02", "2026-11-08")),
    ("this_month", ("2026-11-01", "2026-11-17")), ("last_month", ("2026-10-01", "2026-10-31")),
    ("last_90_days", ("2026-08-20", "2026-11-17")), ("Last 14 days", ("2026-11-04", "2026-11-17")),
    ("2026-09", ("2026-09-01", "2026-09-30")), ("2026-11", ("2026-11-01", "2026-11-17")), ("yesterday", ("2026-11-16", "2026-11-16")),
])
def test_named_windows_resolve_to_exact_dates(frozen_today, window, expected):
    from app.agent.tools import resolve_window

    assert tuple(d.isoformat() for d in resolve_window(window, frozen_today)) == expected


def test_window_argument_matches_explicit_dates(frozen_today):
    by_name = run_tool("summarize_metric", {"metric": "steps", "window": "2026-09"}, "demo")
    by_dates = run_tool("summarize_metric", {"metric": "steps", "start": "2026-09-01", "end": "2026-09-30"}, "demo")
    assert by_name == by_dates and by_name["start"] == "2026-09-01"
    compared = run_tool("compare_periods", {"metric": "sleep_score", "a_window": "week_before_last", "b_window": "last_week"}, "demo")
    assert compared == run_tool("compare_periods", SAMPLE_ARGS["compare_periods"] | {"a_start": "2026-11-02", "a_end": "2026-11-08",
                                                                                      "b_start": "2026-11-09", "b_end": "2026-11-15"}, "demo")


@pytest.mark.parametrize("args", [{"metric": "steps"}, {"metric": "steps", "window": "next_week"}, {"metric": "steps", "window": "2027-01"},
                                  {"metric": "steps", "window": "2026-13"}])
def test_bad_or_missing_windows_are_rejected(frozen_today, args):
    with pytest.raises(ValidationError):
        run_tool("summarize_metric", args, "demo")


def test_convert_units(frozen_today):
    assert run_tool("convert", {"value": 27.4, "from_unit": "km", "to_unit": "mi"}, "demo")["value"] == 17.03
    assert run_tool("convert", {"value": 1.4, "from_unit": "h", "to_unit": "min"}, "demo")["value"] == 84
    pace = run_tool("convert", {"value": 323.6, "from_unit": "s_per_km", "to_unit": "s_per_mi"}, "demo")
    assert pace["value"] == 520.78 and pace["clock"] == "8:41 /mi"
    assert "error" in run_tool("convert", {"value": 5, "from_unit": "km", "to_unit": "h"}, "demo")


def test_common_argument_slips_are_understood(frozen_today):
    # a_metric/b_metric by analogy with a_window, as qwen3:8b sends them
    compared = run_tool("compare_periods", {"a_window": "2026-09", "b_window": "2026-10", "a_metric": "sleep_hours", "b_metric": "sleep_hours"}, "demo")
    assert compared["a"]["start"] == "2026-09-01" and compared["b"]["end"] == "2026-10-31"
    # a stray "day" on a range tool means that one day, even next to a wider window
    one = run_tool("get_daily_series", {"metric": "sleep_score", "window": "last_30_days", "day": "2026-10-31"}, "demo")
    assert [v["date"] for v in one["values"]] == ["2026-10-31"]
    assert run_tool("summarize_metric", {"metric": "steps", "window": "2026-11-11"}, "demo")["n"] == 1
    pace = run_tool("convert", {"value": 327.27, "from_unit": "s_per_km", "to_unit": "min_per_mile"}, "demo")
    assert pace["unit"] == "min_per_mi" and pace["clock"] == "8:47 /mi"
    assert run_tool("convert", {"value": 10, "from_unit": "kilometres", "to_unit": "miles"}, "demo")["value"] == 6.21
