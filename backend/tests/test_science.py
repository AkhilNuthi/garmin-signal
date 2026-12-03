import re

import pytest

from app.agent import science
from app.agent.tools import run_tool
from app.llm import grounding

EVIDENCE = re.compile(r"consensus|review|meta-analysis|trial|cohort|observational|study|guideline|critique|vendor|intervention|analysis")


def test_library_entries_are_complete_and_unique():
    ids = [e["id"] for e in science.library()]
    assert len(ids) == len(set(ids))
    for e in science.library():
        assert e["topic"] and e["claim"] and e["keywords"]
        assert EVIDENCE.search(e["evidence"]), e["id"]
        if e["source"]["doi"] is None:
            assert e["evidence"].startswith("vendor"), e["id"]  # only vendor docs may lack a DOI
        else:
            assert e["source"]["doi"].startswith("10.")
            assert re.search(r"\b(19|20)\d{2}\b", e["source"]["citation"]), e["id"]


@pytest.mark.parametrize(("query", "expected"), [
    ("does alcohol lower my hrv", "alcohol-hrv"),
    ("alcohol and sleep", "alcohol-sleep"),
    ("how many steps a day should I walk", "steps-mortality"),
    ("is my acute chronic load ratio too high", "acwr"),
    ("coffee in the afternoon", "caffeine-sleep"),
    ("how long should my taper be before a marathon", "taper"),
    ("is a low HRV normal", "hrv-normal-values"),
    ("are deep sleep numbers accurate", "wearable-sleep-stages"),
    ("running slower in hot weather", "heat-running"),
])
def test_search_finds_the_right_entry(query, expected):
    assert expected in [e["id"] for e in science.search(query, 3)]


def test_search_returns_nothing_for_unrelated_text():
    assert science.search("quantum chromodynamics lattice") == []


def test_tool_output_and_grounding(frozen_today):
    out = run_tool("lookup_science", {"query": "alcohol hrv"}, "demo")
    assert out["results"] and "keywords" not in out["results"][0]
    first = out["results"][0]
    answer = f"Alcohol lowers overnight HRV in about 4,000 people ({first['source']['citation'][:20]}, 2018)."
    assert grounding.check(answer, [out])["verified"]
    empty = run_tool("lookup_science", {"query": "quantum chromodynamics"}, "demo")
    assert empty["results"] == [] and "from memory" in empty["note"]
