"""The eval set stays runnable: every reference resolves on the demo athlete and scoring behaves."""
import pytest

from evals import reference
from evals.run import cost, load_items, matches, score

ITEMS = load_items(None)


def test_golden_set_is_well_formed():
    assert len(ITEMS) >= 30 and len({i["id"] for i in ITEMS}) == len(ITEMS)
    assert sum(i["reference"] is None for i in ITEMS) >= 5


@pytest.mark.parametrize("item", [i for i in ITEMS if i["reference"]], ids=lambda i: i["id"])
def test_every_reference_computes_a_number(item):
    values = getattr(reference, item["reference"])()
    assert values and all(isinstance(v, int | float) for v in values)


def test_matching_uses_tolerance():
    assert matches("You averaged 70.0 last week.", [70.04])
    assert matches("about 10,577 steps", [10576.9])
    assert not matches("about 65", [70.0])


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
