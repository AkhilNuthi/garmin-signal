import json
import sqlite3

import pytest

from app import database, migrations
from tests import fixtures as fx

V01_SCHEMA = """
CREATE TABLE activities (activity_id TEXT PRIMARY KEY, start_date TEXT NOT NULL, sport TEXT NOT NULL, name TEXT NOT NULL,
  duration_seconds REAL, distance_meters REAL, average_hr REAL, max_hr REAL, average_speed REAL, calories REAL,
  training_effect REAL, raw_json TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE daily_metrics (metric_date TEXT PRIMARY KEY, sleep_seconds REAL, sleep_score REAL, hrv_ms REAL, resting_hr REAL,
  body_battery REAL, stress REAL, raw_json TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE session_notes (activity_id TEXT PRIMARY KEY, rpe INTEGER NOT NULL, note TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE race_results (result_id INTEGER PRIMARY KEY AUTOINCREMENT, event_date TEXT NOT NULL, distance_meters REAL NOT NULL,
  time_seconds REAL NOT NULL, label TEXT NOT NULL DEFAULT 'Race or time trial');
CREATE TABLE preferences (preference_key TEXT PRIMARY KEY, value_json TEXT NOT NULL);
"""


@pytest.fixture
def v01_db(tmp_path, monkeypatch):
    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as db:
        db.executescript(V01_SCHEMA)
        db.execute("INSERT INTO daily_metrics(metric_date,hrv_ms,raw_json) VALUES(?,?,?)", ("2026-11-01", 86, json.dumps(fx.legacy_flat_day())))
        db.execute("INSERT INTO activities(activity_id,start_date,sport,name,raw_json) VALUES('101','2026-11-01','Run','Morning Run',?)", (json.dumps(fx.ACTIVITY_RUN),))
    db.close()
    monkeypatch.setattr(database, "DB_PATH", path)
    return path


def test_fresh_database_reaches_latest_version(isolated_db):
    with sqlite3.connect(isolated_db) as db:
        assert migrations.schema_version(db) == migrations.LATEST_VERSION
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"daily_steps", "journal_entries", "sync_state"} <= tables
    assert not (isolated_db.parent / "backups").exists()


def test_v01_database_is_backed_up_migrated_and_reprocessed(v01_db):
    database.init_db()
    backups = list((v01_db.parent / "backups").glob("*.sqlite3"))
    assert len(backups) == 1 and "-v0-" in backups[0].name
    with sqlite3.connect(backups[0]) as backup:
        assert migrations.schema_version(backup) == 0
    with database.connection() as db:
        day = db.execute("SELECT sleep_score, resting_hr, stress, hrv_ms, bb_high FROM daily_metrics").fetchone()
        steps = db.execute("SELECT steps, distance_m FROM daily_steps").fetchone()
        run = db.execute("SELECT training_load, te_label, is_pr, raw_json FROM activities").fetchone()
    assert tuple(day) == (76, 43, 20, 92, 82)  # 92 is the nightly value, not the weekly 86 stored by v0.1
    assert tuple(steps) == (6413, 5518)
    assert run["training_load"] == 82.57 and run["te_label"] == "TEMPO" and run["is_pr"] == 1
    assert "ownerFullName" not in run["raw_json"]


def test_migrating_twice_is_a_no_op(v01_db):
    database.init_db()
    database.init_db()
    assert len(list((v01_db.parent / "backups").glob("*.sqlite3"))) == 1


def test_failed_migration_rolls_back_version(v01_db, monkeypatch):
    def boom(db):
        db.execute("ALTER TABLE activities ADD COLUMN half_done TEXT")
        raise RuntimeError("boom")

    monkeypatch.setattr(migrations, "MIGRATIONS", [migrations.MIGRATIONS[0], (2, "broken", boom)])
    with pytest.raises(RuntimeError):
        migrations.migrate(v01_db)
    with sqlite3.connect(v01_db) as db:
        assert migrations.schema_version(db) == 1
        assert "half_done" not in {r[1] for r in db.execute("PRAGMA table_info(activities)")}
