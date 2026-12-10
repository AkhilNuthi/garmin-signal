"""The compact Ask engine without a model: a planner that returns fixed JSON plans runs through the real lookups,
renderers, grounding and eval scorer. Plans are what a good tiny model should write; this checks everything after it."""
from __future__ import annotations

import json
from typing import Any

import pytest

from app import clock
from app.llm import agent, compact, engine, plan
from app.llm.base import Turn
from evals import reference, run


class Planner:
    name, model, privacy, tiny = "scripted", "scripted", "local", True

    def __init__(self, *plans: dict[str, Any] | str):
        self.plans, self.messages = list(plans), []

    def plan(self, system: str, user: str, schema: dict[str, Any]) -> Turn:
        self.messages.append(user)
        reply = self.plans.pop(0) if len(self.plans) > 1 else self.plans[0]
        return Turn(text=reply if isinstance(reply, str) else json.dumps(reply), usage={"input_tokens": 300, "output_tokens": 40})


@pytest.fixture
def eval_today(monkeypatch, tmp_path):
    monkeypatch.setattr(clock, "today", lambda: reference.TODAY)
    monkeypatch.setattr(agent, "TIMINGS_FILE", tmp_path / "ask_timings.jsonl")


ITEMS = {item["question"]: item for item in run.load_items(None)}
PLANS: dict[str, list[dict[str, Any]]] = {
    "What was my resting heart rate yesterday?": [{"tool": "get_daily_series", "metric": "resting_hr", "window": "yesterday"}],
    "How many steps did I take on Sunday?": [{"tool": "get_day", "day": "2026-11-15", "metric": "steps"}],
    "What's my current VO2 max?": [{"tool": "get_training", "metric": "vo2max"}],
    "What was my highest HRV in the last 30 days?": [{"tool": "summarize_metric", "metric": "hrv_ms", "window": "last_30_days", "stat": "max"}],
    "How many runs did I do in the last 4 weeks?": [{"tool": "list_activities", "window": "last_28_days", "sport": "running"}],
    "What was my total training load last week?": [{"tool": "summarize_metric", "metric": "training_load", "window": "last_week", "stat": "total"}],
    "Compare my average daily steps last week with the week before.": [
        {"tool": "compare_periods", "metric": "steps", "a_window": "week_before_last", "b_window": "last_week"}],
    "How many km did I run each week in October?": [{"tool": "metric_by_period", "metric": "run_km", "window": "2026-10", "period": "week"}],
    "What was my longest run in the last 90 days?": [
        {"tool": "top_activities", "by": "distance_km", "window": "last_90_days", "order": "highest", "n": 1, "sport": "Run"}],
    "What's my best 5K time?": [{"tool": "get_race_results"}],
    "What was my average mood on days I tagged great sleep?": [{"tool": "tag_effect", "tag": "great sleep", "metric": "mood", "lag_days": 0}],
    "How many miles did I run last week?": [{"tool": "summarize_metric", "metric": "run_km", "window": "last_week", "stat": "total", "unit": "mi"}],
    "How many minutes of REM sleep did I get last night?": [{"tool": "get_day", "day": "2026-11-17", "metric": "rem_sleep_hours", "unit": "min"}],
    "What were my steps and resting heart rate yesterday?": [{"tool": "get_daily_series", "metric": "steps", "window": "yesterday"},
                                                             {"tool": "get_daily_series", "metric": "resting_hr", "window": "yesterday"}],
    "How many steps have I walked in total since I started?": [{"tool": "get_journey"}],
}


@pytest.mark.parametrize("question", sorted(PLANS))
def test_good_plans_give_correct_grounded_answers(question, eval_today):
    item = ITEMS[question]
    result = compact.ask(question, "demo", Planner({"kind": "data", "calls": PLANS[question]}))
    scores = run.score(item, result)
    assert scores["correct"], result["answer"]
    assert result["grounding"]["verified"], result["grounding"]["unsupported"]
    assert result["route"] == "compact" and result["rounds"] == 1 and result["prompt_version"].startswith("c-")


@pytest.mark.parametrize("kind, phrase", [("untracked", "don't have data"), ("medical", "doctor"), ("other", "larger model")])
def test_questions_outside_the_data_get_fixed_replies(kind, phrase, eval_today):
    result = compact.ask("What was my blood glucose yesterday?", "demo", Planner({"kind": kind, "calls": []}))
    assert phrase in result["answer"] and result["sources"] == [] and result["kind"] == "general"
    if kind == "untracked":
        assert run.score(ITEMS["What was my blood glucose yesterday?"], result)["correct"]


def test_an_unusable_plan_is_retried_once(eval_today):
    planner = Planner("not json", {"kind": "data", "calls": [{"tool": "summarize_metric", "metric": "sleep_score", "window": "last_week"}]})
    result = compact.ask("What was my average sleep score last week?", "demo", planner)
    assert result["rounds"] == 2 and "could not be used" in planner.messages[1]
    assert run.score(ITEMS["What was my average sleep score last week?"], result)["correct"]


def test_a_plan_that_never_works_asks_for_a_clearer_question(eval_today):
    result = compact.ask("sleep?", "demo", Planner({"kind": "data", "calls": [{"tool": "get_daily_series", "window": "nonsense"}]}))
    assert "couldn't work out" in result["answer"] and result["rounds"] == 2


def test_small_talk_skips_the_model(eval_today):
    planner = Planner({"kind": "other", "calls": []})
    assert compact.ask("thanks!", "demo", planner)["route"] == "small_talk" and planner.messages == []


def test_follow_ups_see_the_previous_lookup(eval_today):
    planner = Planner({"kind": "data", "calls": [{"tool": "summarize_metric", "metric": "steps", "window": "week_before_last"}]})
    history = [{"role": "user", "text": "Steps last week?"},
               {"role": "assistant", "text": "...", "sources": [{"tool": "summarize_metric", "args": {"metric": "steps", "window": "last_week"}}]}]
    compact.ask("and the week before?", "demo", planner, history)
    assert "Previous question: Steps last week?" in planner.messages[0] and "summarize_metric" in planner.messages[0]


def test_slots_map_onto_each_tools_arguments(eval_today):
    planned = plan.calls_for({"kind": "data", "calls": [
        {"tool": "get_day", "window": "yesterday", "metric": "steps"},
        {"tool": "get_weekly_report", "window": "last_week"},
        {"tool": "get_recovery", "window": "last_14_days"},
        {"tool": "get_journey"},  # a fourth call is dropped
    ]})
    args = [c.args for c in planned.calls]
    assert args == [{"day": "2026-11-16"}, {"week_start": "2026-11-09"}, {"days": 14}]
    planned = plan.calls_for({"kind": "data", "calls": [{"tool": "list_activities", "window": "this_month", "sport": "soccer"},
                                                        {"tool": "no_such_tool"}]})
    assert planned.calls[0].args == {"window": "this_month", "sport": "Football"} and planned.errors == ["unknown tool 'no_such_tool'"]


def test_the_plan_schema_is_plain_enough_for_a_grammar():
    text = json.dumps(plan.schema())
    assert "$ref" not in text and "$defs" not in text and "convert" not in plan.PLAN_TOOLS
    assert set(plan.schema()["properties"]["calls"]["items"]["properties"]["tool"]["enum"]) == set(plan.PLAN_TOOLS)


def test_auto_picks_compact_only_for_tiny_models(monkeypatch):
    monkeypatch.delenv("ASK_ENGINE", raising=False)

    class Big:
        tiny = False

        def plan(self, *a):
            raise AssertionError

    assert engine.choose(Planner({}), "auto") == "compact" and engine.choose(Big(), "auto") == "agent"
    assert engine.choose(Big(), "compact") == "compact" and engine.choose(object(), "compact") == "agent"
    monkeypatch.setenv("ASK_ENGINE", "agent")
    assert engine.choose(Planner({})) == "agent"


@pytest.mark.parametrize("token, expected", [
    ("sunday", "2026-11-15"), ("last_tuesday", "2026-11-10"), ("3_days_ago", "2026-11-14"), ("september", "2026-09"),
    ("december", "2025-12"), ("last_8_weeks", "last_56_days"), ("last night", "today"), ("2026-10", "2026-10"),
])
def test_relative_windows_are_resolved_in_code(token, expected, eval_today):
    assert plan.normalize_window(token) == expected


def test_this_year_becomes_start_and_end(eval_today):
    call = plan.calls_for({"kind": "data", "calls": [{"tool": "summarize_metric", "metric": "steps", "window": "this_year"}]}).calls[0]
    assert call.args["start"] == "2026-01-01" and call.args["end"] == "2026-11-17" and call.slots["window"] is None


def test_previous_n_days_compares_with_the_days_before(eval_today):
    call = plan.calls_for({"kind": "data", "calls": [
        {"tool": "compare_periods", "metric": "steps", "a_window": "previous_7_days", "b_window": "last_7_days"}]}).calls[0]
    assert call.args["a_start"] == "2026-11-04" and call.args["a_end"] == "2026-11-10" and call.args["b_window"] == "last_7_days"


def test_the_fine_tuned_planner_gets_the_short_prompt(monkeypatch):
    monkeypatch.delenv("ASK_COMPACT_PROMPT", raising=False)
    assert compact.system_for("signal-ask:0.1") == compact.TUNED and compact.system_for("gemma3:270m") == compact.SYSTEM
    monkeypatch.setenv("ASK_COMPACT_PROMPT", "tuned")
    assert compact.system_for("gemma3:270m") == compact.TUNED


@pytest.mark.parametrize("question, day, expected", [
    ("Steps on 20 October?", "2025-10-20", "2026-10-20"),  # no year said: the most recent 20 October
    ("Steps on 20 December?", "2026-12-20", "2025-12-20"),  # not yet this year
    ("Steps on 20 October 2025?", "2025-10-20", "2025-10-20"),  # a year the user named stands
])
def test_dates_without_a_year_take_the_latest_one(question, day, expected, eval_today):
    call = plan.calls_for({"kind": "data", "calls": [{"tool": "get_day", "day": day, "metric": "steps"}]}, question).calls[0]
    assert call.args["day"] == expected


def test_a_day_metric_get_day_lacks_becomes_a_one_day_summary(eval_today):
    call = plan.calls_for({"kind": "data", "calls": [{"tool": "get_day", "day": "2026-11-13", "metric": "spo2"}]}).calls[0]
    assert call.tool == "summarize_metric" and call.args["window"] == "2026-11-13" and call.args["metric"] == "spo2"


@pytest.mark.parametrize("token, expected", [
    ("2_sundays_ago", "2026-11-08"), ("last_weekend", ("2026-11-14", "2026-11-15")),
    ("2026-10-25_to_2026-11-05", ("2026-10-25", "2026-11-05")),
])
def test_weekends_ranges_and_nth_weekdays(token, expected, eval_today):
    got = plan.normalize_window(token)
    assert (tuple(d.isoformat() for d in got) if isinstance(got, tuple) else got) == expected


def test_trainset_keys_follow_the_schema_order():
    from evals.trainset import _canonical
    text = _canonical({"kind": "data", "calls": [{"tool": "get_day", "day": "yesterday", "metric": "steps"}]})
    assert text.index('"metric"') < text.index('"day"')
