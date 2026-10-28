from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
DB_PATH = Path(os.getenv("GARMIN_SIGNAL_DB", str(BASE_DIR / "data" / "garmin_signal.sqlite3")))


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys = ON")
        yield db
        db.commit()
    finally:
        db.close()


def init_db() -> None:
    with connection() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS activities (
                activity_id TEXT PRIMARY KEY,
                start_date TEXT NOT NULL,
                sport TEXT NOT NULL,
                name TEXT NOT NULL,
                duration_seconds REAL,
                distance_meters REAL,
                average_hr REAL,
                max_hr REAL,
                average_speed REAL,
                calories REAL,
                training_effect REAL,
                raw_json TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS ix_activities_date ON activities(start_date);
            CREATE TABLE IF NOT EXISTS daily_metrics (
                metric_date TEXT PRIMARY KEY,
                sleep_seconds REAL,
                sleep_score REAL,
                hrv_ms REAL,
                resting_hr REAL,
                body_battery REAL,
                stress REAL,
                raw_json TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS session_notes (
                activity_id TEXT PRIMARY KEY,
                rpe INTEGER NOT NULL CHECK (rpe BETWEEN 1 AND 10),
                note TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS race_results (
                result_id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_date TEXT NOT NULL,
                distance_meters REAL NOT NULL CHECK (distance_meters > 0),
                time_seconds REAL NOT NULL CHECK (time_seconds > 0),
                label TEXT NOT NULL DEFAULT 'Race or time trial'
            );
            CREATE TABLE IF NOT EXISTS preferences (
                preference_key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL
            );
            """
        )


def json_load(value: str | None, fallback: Any = None) -> Any:
    if not value:
        return fallback
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return fallback
