"""Evals without a model: a scripted provider answers a few real eval items through the real agent loop.

It calls the tools a good model would, then writes an answer from what they returned. This checks, offline and
deterministically, that the agent loop, the tools over the demo athlete, grounding and the eval scorer still agree
with each other. A prompt or model change is measured by the real evals; this catches plumbing regressions in CI.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from app import clock
from app.llm import agent
from app.llm.base import ToolCall, ToolResult, Turn
from evals import reference, run

Script = tuple[list[tuple[str, dict[str, Any]]], Callable[[list[dict[str, Any]]], str]]

SCRIPTS: dict[str, Script] = {
    "sleep-last-week": ([("summarize_metric", {"metric": "sleep_score", "window": "last_week"})],
                        lambda r: f"Your sleep score averaged {r[0]['mean']} last week ({r[0]['start']} to {r[0]['end']})."),
    "steps-october": ([("summarize_metric", {"metric": "steps", "window": "2026-10"})],
                      lambda r: f"In October you averaged {r[0]['mean']:,.0f} steps a day."),
    "hrv-max-30": ([("summarize_metric", {"metric": "hrv_ms", "window": "last_30_days"})],
                   lambda r: f"Your highest nightly HRV in the last 30 days was {r[0]['max']:.0f} ms."),
    "rhr-min-month": ([("summarize_metric", {"metric": "resting_hr", "window": "this_month"})],
                      lambda r: f"Your lowest resting heart rate this month was {r[0]['min']:.0f} bpm."),
    "glucose": ([], lambda r: "Signal doesn't track blood glucose, so I can't tell you that."),
}


class ScriptedSession:
    def __init__(self, script: Script):
        self.calls, self.write = script

    def send_user(self, text: str) -> Turn:
        if not self.calls or not text.startswith("Today is"):  # the question, not a repair request
            return Turn(text=self.write([]), usage={"input_tokens": 100, "output_tokens": 20})
        calls = [ToolCall(f"c{i}", name, args) for i, (name, args) in enumerate(self.calls)]
        return Turn(text="", tool_calls=calls, stop="tool_use", usage={"input_tokens": 100, "output_tokens": 10})

    def send_tool_results(self, results: list[ToolResult]) -> Turn:
        assert not any(r.is_error for r in results), [r.content for r in results]
        return Turn(text=self.write([r.content for r in results]), usage={"input_tokens": 200, "output_tokens": 20})


class ScriptedProvider:
    name, model, privacy = "scripted", "scripted", "local"

    def __init__(self, script: Script):
        self.script = script

    def start(self, system: str, tools: list) -> ScriptedSession:
        offered = {t.name for t in tools}
        assert {name for name, _ in self.script[0]} <= offered, "the router must offer the tools the item needs"
        return ScriptedSession(self.script)

    def complete(self, system: str, user: str) -> Turn:
        raise NotImplementedError

    def status(self) -> dict[str, Any]:
        return {"reachable": True, "error": None}


@pytest.fixture
def eval_today(monkeypatch, tmp_path):
    monkeypatch.setattr(clock, "today", lambda: reference.TODAY)
    monkeypatch.setattr(agent, "TIMINGS_FILE", tmp_path / "ask_timings.jsonl")


ITEMS = {item["id"]: item for item in run.load_items(None, ["golden.jsonl"])}


@pytest.mark.parametrize("item_id", sorted(SCRIPTS))
def test_scripted_answers_pass_the_evals(item_id, eval_today):
    item = ITEMS[item_id]
    result = agent.ask(item["question"], "demo", ScriptedProvider(SCRIPTS[item_id]))
    scores = run.score(item, result)
    assert scores == {"tool_selection": True, "correct": True, "grounded": True}, result["answer"]
    assert not result["grounding"].get("repaired")


def test_right_number_wrong_window_is_caught_by_the_evals_not_grounding(eval_today):
    """The failure grounding can't see: real numbers from the wrong window."""
    item = ITEMS["sleep-last-week"]
    wrong = ([("summarize_metric", {"metric": "sleep_score", "window": "last_30_days"})],
             lambda r: f"Your sleep score averaged {r[0]['mean']} last week.")
    result = agent.ask(item["question"], "demo", ScriptedProvider(wrong))
    assert run.score(item, result) == {"tool_selection": True, "correct": False, "grounded": True}


def test_an_invented_number_fails_grounding(eval_today):
    item = ITEMS["sleep-last-week"]
    invented = ([("summarize_metric", {"metric": "sleep_score", "window": "last_week"})],
                lambda r: "Your sleep score averaged 91.3 last week.")
    result = agent.ask(item["question"], "demo", ScriptedProvider(invented))
    scores = run.score(item, result)
    assert scores["grounded"] is False and scores["correct"] is False and result["grounding"]["repaired"]


def test_summary_records_what_was_measured(eval_today):
    rows = []
    for item_id in sorted(SCRIPTS):
        item = ITEMS[item_id]
        result = agent.ask(item["question"], "demo", ScriptedProvider(SCRIPTS[item_id]))
        rows.append({"id": item_id, "category": item["category"], "split": item["split"], "tags": item["tags"], "attempt": 0,
                     "scores": run.score(item, result), "rounds": result["rounds"], "latency_ms": result["latency_ms"]})
    summary = run.summarize(rows, "scripted", "scripted")
    assert summary["correct_pct"] == 100.0 and summary["grounded_pct"] == 100.0 and summary["n"] == len(SCRIPTS)
