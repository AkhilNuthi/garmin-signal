"""Downloading a local model from Settings: Ollama's pull progress is relayed as Server-Sent Events."""
from __future__ import annotations

import json

import requests


class Pulled:
    def __init__(self, lines, status=200):
        self.lines, self.status_code, self.text = lines, status, "boom"

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def iter_lines(self):
        return [json.dumps(line).encode() for line in self.lines]


def _events(response):
    return [json.loads(block.removeprefix("data: ")) for block in response.text.strip().split("\n\n")]


def test_pull_relays_progress_then_done(client, monkeypatch):
    sent = {}

    def post(url, json, stream, timeout):
        sent.update(url=url, body=json)
        return Pulled([{"status": "pulling manifest"}, {"status": "downloading", "completed": 50, "total": 100}, {"status": "success"}])
    monkeypatch.setattr("app.api.routes_ask.requests.post", post)
    events = _events(client.post("/api/llm/pull", json={"model": "signal-ask:0.1"}))
    assert sent["url"].endswith("/api/pull") and sent["body"] == {"model": "signal-ask:0.1", "stream": True}
    assert events[1] == {"type": "progress", "status": "downloading", "completed": 50, "total": 100}
    assert events[-1] == {"type": "done", "model": "signal-ask:0.1"}


def test_pull_reports_ollama_errors_and_absence(client, monkeypatch):
    monkeypatch.setattr("app.api.routes_ask.requests.post", lambda *a, **k: Pulled([{"error": "file does not exist"}]))
    assert _events(client.post("/api/llm/pull", json={}))[-1]["type"] == "error"

    def down(*a, **k):
        raise requests.ConnectionError("refused")
    monkeypatch.setattr("app.api.routes_ask.requests.post", down)
    assert "isn't running" in _events(client.post("/api/llm/pull", json={}))[-1]["detail"]


def test_pull_rejects_odd_model_names(client):
    assert client.post("/api/llm/pull", json={"model": "x; rm -rf /"}).status_code == 422


def test_status_lists_the_model_presets(client):
    presets = client.get("/api/llm/status").json()["presets"]
    assert [p["key"] for p in presets] == ["compact", "large"]
