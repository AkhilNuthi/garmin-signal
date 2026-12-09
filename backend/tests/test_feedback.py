"""Answer ids, thumbs up / down, and turning thumbs-down into draft eval items."""
import json
import sys
from pathlib import Path

import pytest

from app.api import routes_ask
from app.llm import agent, feedback
from app.llm.base import Turn

from .test_llm import FakeProvider, call

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import feedback_to_evals  # noqa: E402


@pytest.fixture
def logs(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "TIMINGS_FILE", tmp_path / "ask_timings.jsonl")
    monkeypatch.delenv("ASK_FEEDBACK_FILE", raising=False)
    return tmp_path


def _ask(client, monkeypatch, text="You took more steps than usual."):
    provider = FakeProvider([call("summarize_metric", {"metric": "steps", "window": "last_week"}), Turn(text=text)])
    monkeypatch.setattr(routes_ask, "get_provider", lambda: provider)
    return client.post("/api/ask", json={"question": "Steps last week?"}).json()


def test_every_answer_has_an_id_that_is_also_logged(logs, frozen_today):
    result = agent.ask("hi", "demo", FakeProvider([]))
    data = agent.ask("Steps last week?", "demo", FakeProvider([Turn(text="Sure.")]))
    entries = [json.loads(line) for line in (logs / "ask_timings.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [e["answer_id"] for e in entries] == [result["answer_id"], data["answer_id"]] and len(result["answer_id"]) == 32
    for entry in entries:  # the names the AI health panel reads
        assert {"answer_id", "prompt_version", "model", "provider", "latency_ms", "verified", "repaired", "summary"} <= set(entry)
        assert "output_tokens" in entry["summary"]


def test_feedback_is_stored_with_the_question_and_answer(client, logs, frozen_today, monkeypatch):
    answer = _ask(client, monkeypatch)
    response = client.post("/api/ask/feedback", json={"answer_id": answer["answer_id"], "rating": "down", "comment": "  Wrong week.  "})
    assert response.status_code == 200 and response.json()["saved"]
    entry = json.loads((logs / "ask_feedback.jsonl").read_text(encoding="utf-8"))
    assert entry["rating"] == "down" and entry["comment"] == "Wrong week." and entry["question"] == "Steps last week?"
    assert entry["answer"] == answer["answer"] and entry["model"] == "fake-1" and entry["provider"] == "fake"
    assert entry["prompt_version"] == answer["prompt_version"] and entry["timestamp"]


def test_feedback_file_can_be_overridden(client, logs, frozen_today, monkeypatch):
    monkeypatch.setenv("ASK_FEEDBACK_FILE", str(logs / "elsewhere.jsonl"))
    answer = _ask(client, monkeypatch)
    assert client.post("/api/ask/feedback", json={"answer_id": answer["answer_id"], "rating": "up"}).status_code == 200
    assert (logs / "elsewhere.jsonl").exists() and not (logs / "ask_feedback.jsonl").exists()


@pytest.mark.parametrize("body", [
    {"answer_id": "not-an-id", "rating": "up"},
    {"answer_id": "a" * 32, "rating": "meh"},
    {"answer_id": "a" * 32, "rating": "down", "comment": "x" * 501},
])
def test_bad_feedback_is_rejected(client, body):
    assert client.post("/api/ask/feedback", json=body).status_code == 422


def test_unknown_answer_is_404(client, logs):
    assert client.post("/api/ask/feedback", json={"answer_id": "b" * 32, "rating": "up"}).status_code == 404
    assert not (logs / "ask_feedback.jsonl").exists()


def test_recent_answers_are_bounded(monkeypatch):
    monkeypatch.setattr(feedback, "RECENT_MAX", 3)
    for i in range(5):
        feedback.remember(f"{i:032x}", question=str(i))
    assert feedback.recall(f"{0:032x}") is None and feedback.recall(f"{4:032x}")["question"] == "4"


def test_demo_only_refuses_feedback(client, logs, monkeypatch):
    monkeypatch.setenv("SIGNAL_DEMO_ONLY", "1")
    assert client.post("/api/ask/feedback", json={"answer_id": "c" * 32, "rating": "up"}).status_code == 403
    assert client.get("/api/llm/status").json()["feedback"] is False


def test_feedback_needs_the_password_when_one_is_set(client, logs):
    assert client.put("/api/auth/password", json={"new_password": "correct horse battery"}).status_code == 200
    client.cookies.clear()
    assert client.post("/api/ask/feedback", json={"answer_id": "c" * 32, "rating": "up"}).status_code == 401


def test_thumbs_down_become_draft_eval_items(tmp_path):
    rows = [
        {"timestamp": "t1", "answer_id": "1" * 32, "rating": "down", "comment": "wrong week", "question": "Steps last week?",
         "answer": "You took 9 steps.", "kind": "data", "model": "m", "provider": "p", "prompt_version": "v1"},
        {"timestamp": "t2", "answer_id": "2" * 32, "rating": "down", "comment": None, "question": "HRV?", "answer": "50", "kind": "data"},
        {"timestamp": "t3", "answer_id": "2" * 32, "rating": "up", "comment": None, "question": "HRV?", "answer": "50"},  # changed mind
        {"timestamp": "t4", "answer_id": "3" * 32, "rating": "down", "comment": None, "question": "What was my HRV last night?", "answer": "x"},
        {"timestamp": "t5", "answer_id": "4" * 32, "rating": "down", "comment": None, "question": "steps last week?", "answer": "y"},
    ]
    source, out = tmp_path / "ask_feedback.jsonl", tmp_path / "review.jsonl"
    source.write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n", encoding="utf-8")
    assert feedback_to_evals.main(["--file", str(source), "--out", str(out)]) == 0
    drafts = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert [d["question"] for d in drafts] == ["Steps last week?"]  # latest rating wins; known eval questions and repeats skipped
    draft = drafts[0]
    assert draft["id"].startswith("fb-") and draft["category"] == "feedback" and draft["check"] == "judge" and "wrong week" in draft["rubric"]
    assert draft["_feedback"]["answer"] == "You took 9 steps." and draft["_feedback"]["prompt_version"] == "v1"
