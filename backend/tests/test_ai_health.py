from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from app.llm import agent
from app.services import ai_health

NOW = datetime(2026, 11, 17, 12, tzinfo=UTC)


def _ts(days_ago: float) -> str:
    return (NOW - timedelta(days=days_ago)).isoformat(timespec="seconds")


def _q(days_ago=1, latency=4000, verified=True, repaired=False, model="qwen3:8b", provider="ollama", pv="v1", tokens=100, gen_ms=4000, **extra):
    row = {"timestamp": _ts(days_ago), "provider": provider, "model": model, "latency_ms": latency, "verified": verified,
           "repaired": repaired, "rounds": 1, "route": {"topics": [], "tools": 22}, "summary": {"output_tokens": tokens, "generate_ms": gen_ms}}
    if pv:
        row["prompt_version"] = pv
    return {**row, **extra}


@pytest.fixture
def logs(tmp_path, monkeypatch):
    timings, feedback = tmp_path / "ask_timings.jsonl", tmp_path / "ask_feedback.jsonl"
    monkeypatch.setattr(agent, "TIMINGS_FILE", timings)
    monkeypatch.delenv("ASK_FEEDBACK_FILE", raising=False)

    def write(questions=(), ratings=(), junk=""):
        timings.write_text(junk + "".join(json.dumps(r) + "\n" for r in questions), encoding="utf-8")
        feedback.write_text("".join(json.dumps(r) + "\n" for r in ratings), encoding="utf-8")
    return write


def test_health_summarises_speed_grounding_and_feedback(logs):
    logs(
        questions=[_q(latency=1000), _q(latency=2000, repaired=True), _q(latency=3000, verified=False, repaired=True),
                   _q(latency=10000, model="qwen3:4b", pv="v2", tokens=300, gen_ms=6000),
                   _q(latency=5, route="small_talk", summary={}),
                   _q(days_ago=30, latency=99999)],  # outside the window
        ratings=[{"timestamp": _ts(1), "answer_id": "a", "rating": "up", "model": "qwen3:8b", "prompt_version": "v1"},
                 {"timestamp": _ts(0.5), "answer_id": "a", "rating": "down", "model": "qwen3:8b", "prompt_version": "v1",
                  "question": "How did I sleep " + "really " * 40 + "last week?"},
                 {"timestamp": _ts(0.4), "answer_id": "b", "rating": "up", "model": "qwen3:4b", "prompt_version": "v2"},
                 {"timestamp": _ts(0.3), "rating": "meh"}],
        junk="not json\n{\"broken\": \n[1, 2]\n",
    )
    out = ai_health.health(days=7, now=NOW)
    assert out["questions"] == 5 and out["small_talk"] == 1
    assert out["latency_p50_ms"] == 3000 and out["latency_p95_ms"] == 10000
    assert out["verified_rate"] == 0.75 and out["repair_rate"] == 0.5
    assert out["tokens_per_s"] == round(600 / 18, 1)  # 100+100+100+300 tokens over 4+4+4+6 s
    assert out["feedback"] == {"up": 1, "down": 1, "up_rate": 0.5}  # "a" changed its mind; "meh" is ignored

    by_model = {r["model"]: r for r in out["by_model"]}
    assert by_model["qwen3:8b"]["questions"] == 4 and by_model["qwen3:8b"]["down"] == 1
    assert by_model["qwen3:4b"]["tokens_per_s"] == 50.0 and by_model["qwen3:4b"]["up"] == 1
    assert {r["prompt_version"]: r["questions"] for r in out["by_prompt_version"]} == {"v1": 4, "v2": 1}

    [down] = out["recent_down"]
    assert down["answer_id"] == "a" and len(down["question"]) <= ai_health.QUESTION_CHARS and down["question"].endswith("…")


def test_old_entries_without_versions_and_missing_files(logs):
    assert ai_health.health(now=NOW)["questions"] == 0  # no files yet
    logs(questions=[_q(pv=None, summary=None, latency=None)])
    out = ai_health.health(now=NOW)
    assert out["questions"] == 1 and out["latency_p50_ms"] is None and out["tokens_per_s"] is None
    assert out["by_prompt_version"][0]["prompt_version"] == "unknown"
    assert out["feedback"] == {"up": 0, "down": 0, "up_rate": None}


def test_only_the_end_of_a_large_log_is_read(tmp_path):
    path = tmp_path / "big.jsonl"
    path.write_text("".join(json.dumps({"i": i}) + "\n" for i in range(1000)), encoding="utf-8")
    rows = ai_health.read_jsonl(path, max_bytes=200)
    assert rows and rows[-1] == {"i": 999} and len(rows) < 30


def test_health_endpoint_and_demo_only_hides_questions(client, logs, monkeypatch):
    now = datetime.now(UTC).isoformat(timespec="seconds")
    logs(questions=[{**_q(), "timestamp": now}],
         ratings=[{"timestamp": now, "answer_id": "x", "rating": "down", "model": "qwen3:8b", "question": "Steps yesterday?"}])
    body = client.get("/api/ai/health?days=7").json()
    assert body["questions"] == 1 and body["recent_down"][0]["question"] == "Steps yesterday?"
    assert client.get("/api/ai/health?days=0").status_code == 422
    monkeypatch.setenv("SIGNAL_DEMO_ONLY", "1")
    body = client.get("/api/ai/health").json()
    assert body["feedback"]["down"] == 1 and body["recent_down"][0]["question"] is None
