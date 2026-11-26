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
    "get_activity": {"activity_id": "missing"},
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
    assert out["n"] > 0, metric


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
