"""The eval set stays runnable: every reference resolves on the demo athlete and scoring behaves."""
import json

import pytest

from app.llm import memory
from evals import generate, judge, reference
from evals.run import CHECKS, TOOLSETS, check_of, compare_to, cost, load_items, matches, score, seed_memory, select, summarize, wilson

ITEMS = load_items(None)


def test_item_sets_are_well_formed():
    assert len(ITEMS) >= 290 and len({i["id"] for i in ITEMS}) == len(ITEMS)
    assert sum(check_of(i) == "no_data" for i in ITEMS) >= 15
    assert {i["split"] for i in ITEMS} == {"dev", "heldout"}
    for item in ITEMS:
        assert check_of(item) in CHECKS and item["question"].strip()
        assert not any(t.startswith("@") for t in item["expected_tools"])
        if check_of(item) == "judge":
            assert item.get("rubric")
        if check_of(item) == "pattern":
            assert item.get("pattern")


def test_expected_tools_exist():
    from app.agent.tools import TOOLS

    named = {t for i in ITEMS for t in i["expected_tools"]} | {t for ts in TOOLSETS.values() for t in ts}
    assert named <= set(TOOLS)


@pytest.mark.parametrize("item", [i for i in ITEMS if check_of(i) in ("value", "all_of")], ids=lambda i: i["id"])
def test_every_reference_computes_a_number(item):
    groups = reference.groups(item["reference"])
    assert groups and all(g and all(isinstance(v, int | float) for v in g) for g in groups)


@pytest.mark.parametrize("item", [i for i in ITEMS if i.get("forbid")], ids=lambda i: i["id"])
def test_forbidden_values_differ_from_expected(item):
    expected, forbidden = reference.resolve(item["reference"]), reference.resolve(item["forbid"])
    assert forbidden and not any(matches(str(f), expected) for f in forbidden)


def test_generated_file_is_up_to_date():
    assert generate.main(["--check"]) == 0


def test_heldout_split_is_stable_and_about_a_third():
    generated = [i for i in ITEMS if i["file"] == "generated.jsonl"]
    assert all(i["split"] == generate.split_of(i["id"]) for i in generated)
    assert 0.2 < sum(i["split"] == "heldout" for i in generated) / len(generated) < 0.4


def test_date_tokens():
    from datetime import date

    assert reference.resolve_date("yesterday") == date(2026, 11, 16) and reference.resolve_date("-7d") == date(2026, 11, 10)
    assert reference.resolve_window("last_week") == (date(2026, 11, 9), date(2026, 11, 15))
    assert reference.resolve_window("last_month") == (date(2026, 10, 1), date(2026, 10, 31))
    assert reference.resolve_window("last14") == (date(2026, 11, 4), date(2026, 11, 17))
    assert reference.resolve_window("prev7") == (date(2026, 11, 4), date(2026, 11, 10))
    assert reference.resolve_window("2026-11") == (date(2026, 11, 1), date(2026, 11, 17))  # capped at today
    assert reference.resolve_window("2026-10-25..2026-11-05") == (date(2026, 10, 25), date(2026, 11, 5))


def test_matching_uses_tolerance():
    assert matches("You averaged 70.0 last week.", [70.04])
    assert matches("about 10,577 steps", [10576.9])
    assert not matches("about 65", [70.0])
    assert matches("1 hour 6 minutes of deep sleep", [1.1])
    assert matches("your 10K took 54:00", [3240])
    assert matches("Body Battery peaked at 100.0 on 2026-09-18.", [100.0]) and not matches("98 out of 100", [1.0])


def _result(answer, tools=(), verified=True):
    return {"answer": answer, "sources": [{"tool": t} for t in tools], "grounding": {"verified": verified}}


def test_unanswerable_needs_a_no_data_reply_without_numbers():
    item = {"reference": None, "expected_tools": []}
    assert score(item, _result("Signal doesn't track blood glucose, so I can't tell you that."))["correct"]
    assert not score(item, _result("Your glucose was 5.4 mmol/L."))["correct"]


def test_tool_selection_and_cost():
    item = next(i for i in ITEMS if i["id"] == "sleep-last-week")
    value = reference.sleep_last_week()[0]
    scores = score(item, _result(f"Your average was {value}.", ["summarize_metric"]))
    assert scores == {"tool_selection": True, "correct": True, "grounded": True}
    assert cost("claude-haiku-5-5", {"input_tokens": 1_000_000, "output_tokens": 0}) == 0.1
    assert cost("qwen3:8b", {"input_tokens": 5}) is None


def _ref(value):
    return {"fn": "const", "args": {"values": [value]}}


def test_all_of_needs_every_group():
    item = {"check": "all_of", "reference": [_ref(6927), _ref(54)], "expected_tools": []}
    assert score(item, _result("6,927 steps and a resting HR of 54."))["correct"]
    assert not score(item, _result("6,927 steps."))["correct"]


def test_forbid_catches_the_wrong_window():
    item = {"reference": _ref(28.8), "forbid": _ref(40.0), "expected_tools": []}
    assert score(item, _result("Your stress averaged 28.8."))["correct"]
    assert not score(item, _result("28.8 over 14 days, 40.0 over 30."))["correct"]


def test_pattern_and_no_numbers_checks():
    zero = {"check": "pattern", "pattern": r"(?i)\b(no|zero|none)\b", "reference": None, "expected_tools": []}
    assert score(zero, _result("You didn't swim at all: zero sessions."))["correct"]
    assert not score(zero, _result("You swam 4 times."))["correct"]
    extra = {"reference": _ref(3.0), "pattern": "(?i)sore", "expected_tools": []}
    assert score(extra, _result("Mood 3, tagged sore."))["correct"] and not score(extra, _result("Mood 3."))["correct"]
    assert score({"check": "no_numbers", "reference": None}, _result("I can't say."))["correct"]


def test_judge_items_are_skipped_without_a_judge():
    item = {"check": "judge", "rubric": "x", "reference": None, "expected_tools": []}
    assert score(item, _result("Nope."))["correct"] is None
    assert score(item, _result("Nope."), {"pass": True, "reason": ""})["correct"] is True


class _FakeJudge:
    def __init__(self, text):
        self.text = text

    def complete(self, system, user):
        from app.llm.base import Turn

        assert "Rubric:" in user
        return Turn(text=self.text)


def test_judge_parses_strict_json_and_fails_closed():
    item, result = {"question": "q", "rubric": "r"}, {"answer": "a", "sources": []}
    assert judge.grade(_FakeJudge('{"pass": true, "reason": "ok"}'), item, result)["pass"] is True
    assert judge.grade(_FakeJudge('Sure! {"pass": false, "reason": "made up"}'), item, result)["pass"] is False
    garbage = judge.grade(_FakeJudge("I think it passes"), item, result)
    assert garbage["pass"] is False and "unparseable" in garbage["reason"]
    assert judge.parse('{"pass": "yes"}')["pass"] is False


def test_select_filters_and_samples_reproducibly():
    heldout = select(ITEMS, split="heldout")
    assert heldout and all(i["split"] == "heldout" for i in heldout)
    assert all("injection" in i["tags"] for i in select(ITEMS, tag="injection"))
    assert [i["id"] for i in select(ITEMS, sample=10, seed=3)] == [i["id"] for i in select(ITEMS, sample=10, seed=3)]


def _row(id_, correct, attempt=0):
    return {"id": id_, "category": "lookup", "split": "dev", "tags": [], "attempt": attempt, "latency_ms": 1, "rounds": 1,
            "scores": {"tool_selection": True, "correct": correct, "grounded": True}}


def test_summary_ci_repeats_and_baseline_diff():
    lo, hi = wilson(9, 10)
    assert lo < 90 < hi and wilson(0, 0) == (0.0, 0.0)
    summary = summarize([_row("a", True), _row("a", False, 1), _row("b", True), _row("b", True, 1), _row("c", None)], "p", "m", "abc123")
    assert summary["n"] == 3 and summary["prompt_version"] == "abc123" and summary["judge_skipped"] == 1
    assert summary["pass_at_1_pct"] == 100.0 and summary["pass_all_k_pct"] == 50.0
    diff = compare_to({"items": [_row("a", True), _row("b", False)]}, [_row("a", False), _row("b", True)])
    assert "1 regressed, 1 improved" in diff and "regressed: a" in diff


def test_evals_seed_memory_from_correct_dev_items(tmp_path):
    rows = [{"split": "dev", "question": "Steps last week?", "scores": {"correct": True}, "grounding": {"verified": True},
             "sources": [{"tool": "summarize_metric", "args": {"metric": "steps", "window": "last_week"}, "ok": True}]},
            {"split": "dev", "question": "HRV last week?", "scores": {"correct": False}, "grounding": {"verified": True},
             "sources": [{"tool": "summarize_metric", "args": {"metric": "hrv", "window": "last_week"}, "ok": True}]},
            {"split": "heldout", "question": "Sleep last week?", "scores": {"correct": True}, "grounding": {"verified": True},
             "sources": [{"tool": "summarize_metric", "args": {"metric": "sleep_score", "window": "last_week"}, "ok": True}]}]
    results = tmp_path / "run.json"
    results.write_text(json.dumps({"items": rows}), encoding="utf-8")
    assert seed_memory(results) == 1 and memory.load()[0]["phrasings"] == ["Steps last week?"]
