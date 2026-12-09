"""Test isolation: never touch the real SQLite database, log file or Garmin account.

Environment variables are set at import time, before any ``app`` module is
imported, because the app reads its paths when first loaded.
"""
from __future__ import annotations

import os
import tempfile
from datetime import date
from pathlib import Path

_SESSION_DIR = Path(tempfile.mkdtemp(prefix="garmin-signal-tests-"))
os.environ["GARMIN_SIGNAL_DB"] = str(_SESSION_DIR / "session.sqlite3")
os.environ["GARMIN_SIGNAL_LOG_FILE"] = str(_SESSION_DIR / "app.log")
os.environ["GARMIN_PERSONAL_API_KEY"] = ""
os.environ["APP_TIMEZONE"] = ""
os.environ["OLLAMA_WARMUP"] = "0"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import clock, database  # noqa: E402

FROZEN_TODAY = date(2026, 11, 17)


@pytest.fixture(autouse=True)
def isolated_db(monkeypatch, tmp_path):
    """Give every test a fresh, migrated database."""
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "test.sqlite3")
    monkeypatch.setenv("ASK_MEMORY_FILE", str(tmp_path / "ask_memory.json"))
    database.init_db()
    yield tmp_path / "test.sqlite3"


@pytest.fixture(autouse=True)
def unloads(monkeypatch):
    """Never tell the real Ollama to drop a model (switching provider in a test would); record the calls instead."""
    from app.llm import ollama_provider

    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(ollama_provider, "unload", lambda url, model: calls.append((url, model)) or True)
    return calls


@pytest.fixture
def frozen_today(monkeypatch):
    monkeypatch.setattr(clock, "today", lambda: FROZEN_TODAY)
    return FROZEN_TODAY


@pytest.fixture
def client():
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client
