"""Versioned SQLite schema migrations keyed by ``PRAGMA user_version``.

Each migration runs in its own transaction together with the version bump, so a
failure leaves the database at the previous version. Before upgrading an existing
database a full copy is written to ``<db dir>/backups``.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from .observability import logger

BACKUPS_TO_KEEP = 5


def _add_column(db: sqlite3.Connection, table: str, column: str, declaration: str) -> None:
    existing = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
    if column not in existing:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")


def _m1_baseline(db: sqlite3.Connection) -> None:
    """Schema shipped in v0.1 (no-op for databases created by that version)."""
    for statement in (
        """CREATE TABLE IF NOT EXISTS activities (
            activity_id TEXT PRIMARY KEY, start_date TEXT NOT NULL, sport TEXT NOT NULL, name TEXT NOT NULL,
            duration_seconds REAL, distance_meters REAL, average_hr REAL, max_hr REAL, average_speed REAL,
            calories REAL, training_effect REAL, raw_json TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
        "CREATE INDEX IF NOT EXISTS ix_activities_date ON activities(start_date)",
        """CREATE TABLE IF NOT EXISTS daily_metrics (
            metric_date TEXT PRIMARY KEY, sleep_seconds REAL, sleep_score REAL, hrv_ms REAL, resting_hr REAL,
            body_battery REAL, stress REAL, raw_json TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
        """CREATE TABLE IF NOT EXISTS session_notes (
            activity_id TEXT PRIMARY KEY, rpe INTEGER NOT NULL CHECK (rpe BETWEEN 1 AND 10),
            note TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
        """CREATE TABLE IF NOT EXISTS race_results (
            result_id INTEGER PRIMARY KEY AUTOINCREMENT, event_date TEXT NOT NULL,
            distance_meters REAL NOT NULL CHECK (distance_meters > 0),
            time_seconds REAL NOT NULL CHECK (time_seconds > 0),
            label TEXT NOT NULL DEFAULT 'Race or time trial')""",
        "CREATE TABLE IF NOT EXISTS preferences (preference_key TEXT PRIMARY KEY, value_json TEXT NOT NULL)",
    ):
        db.execute(statement)


ACTIVITY_COLUMNS_V2 = {
    "start_time_local": "TEXT", "training_load": "REAL", "anaerobic_te": "REAL", "te_label": "TEXT",
    "hr_zone_1_s": "REAL", "hr_zone_2_s": "REAL", "hr_zone_3_s": "REAL", "hr_zone_4_s": "REAL", "hr_zone_5_s": "REAL",
    "steps": "INTEGER", "cadence_spm": "REAL", "stride_cm": "REAL", "elevation_gain_m": "REAL", "max_speed": "REAL",
    "location_name": "TEXT", "is_pr": "INTEGER", "moderate_min": "REAL", "vigorous_min": "REAL",
}

DAILY_COLUMNS_V2 = {
    "sleep_need_min": "REAL", "sleep_qualifier": "TEXT", "deep_s": "REAL", "light_s": "REAL", "rem_s": "REAL", "awake_s": "REAL",
    "bb_high": "REAL", "bb_low": "REAL", "bb_charged": "REAL", "bb_drained": "REAL",
    "intensity_moderate": "REAL", "intensity_vigorous": "REAL", "intensity_goal": "REAL",
    "calories_active": "REAL", "calories_total": "REAL", "floors_up": "REAL", "floors_goal": "REAL",
    "hrv_status": "TEXT", "hrv_weekly_avg": "REAL", "hrv_balanced_low": "REAL", "hrv_balanced_high": "REAL",
    "respiration_avg": "REAL", "spo2_avg": "REAL", "stress_qualifier": "TEXT", "vo2max": "REAL",
}


def _m2_columns(db: sqlite3.Connection) -> None:
    for column, declaration in ACTIVITY_COLUMNS_V2.items():
        _add_column(db, "activities", column, declaration)
    for column, declaration in DAILY_COLUMNS_V2.items():
        _add_column(db, "daily_metrics", column, declaration)


def _m3_tables(db: sqlite3.Connection) -> None:
    for statement in (
        """CREATE TABLE IF NOT EXISTS daily_steps (
            step_date TEXT PRIMARY KEY, steps INTEGER, step_goal INTEGER, distance_m REAL,
            source TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
        """CREATE TABLE IF NOT EXISTS journal_entries (
            entry_date TEXT PRIMARY KEY,
            mood INTEGER CHECK (mood BETWEEN 1 AND 5),
            energy INTEGER CHECK (energy BETWEEN 1 AND 5),
            note TEXT NOT NULL DEFAULT '', tags_json TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
        """CREATE TABLE IF NOT EXISTS sync_state (
            stream TEXT PRIMARY KEY, last_synced_date TEXT, last_success_at TEXT,
            last_error TEXT, last_rows INTEGER)""",
    ):
        db.execute(statement)


def _m4_home(db: sqlite3.Connection) -> None:
    db.execute(
        """CREATE TABLE IF NOT EXISTS home_location (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            summary_json TEXT NOT NULL, outlines_json TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")


def _m5_predictions(db: sqlite3.Connection) -> None:
    db.execute(
        """CREATE TABLE IF NOT EXISTS predictions (
            model TEXT NOT NULL, model_version TEXT NOT NULL, target TEXT NOT NULL, target_date TEXT NOT NULL,
            point REAL NOT NULL, lo REAL, hi REAL, coverage REAL, baseline_skill REAL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (model, target, target_date))""")


def _m6_secrets(db: sqlite3.Connection) -> None:
    """Credentials entered in the app (the Garmin key). Kept apart from preferences, which are exported."""
    db.execute(
        """CREATE TABLE IF NOT EXISTS secrets (
            secret_key TEXT PRIMARY KEY, value TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")


def _m7_weather(db: sqlite3.Connection) -> None:
    """Hourly weather at the home city (Open-Meteo), for heat-adjusted performance."""
    db.execute(
        """CREATE TABLE IF NOT EXISTS weather_hourly (
            obs_date TEXT NOT NULL, hour INTEGER NOT NULL CHECK (hour BETWEEN 0 AND 23),
            temp_c REAL, dew_point_c REAL, rh REAL, apparent_c REAL,
            PRIMARY KEY (obs_date, hour))""")


def _m8_weekly_reports(db: sqlite3.Connection) -> None:
    db.execute(
        """CREATE TABLE IF NOT EXISTS weekly_reports (
            week_start TEXT PRIMARY KEY, facts_json TEXT NOT NULL, body_md TEXT NOT NULL,
            generator TEXT NOT NULL, grounded INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")


def _m9_explorer(db: sqlite3.Connection) -> None:
    """GPS tracks (simplified, encoded polylines) and the explorer tiles derived from them. Never exported."""
    db.execute(
        """CREATE TABLE IF NOT EXISTS activity_tracks (
            activity_id TEXT PRIMARY KEY REFERENCES activities(activity_id) ON DELETE CASCADE,
            status TEXT NOT NULL CHECK (status IN ('ok','no_gps','unavailable','error')),
            source TEXT, segments_json TEXT, points_raw INTEGER, points_kept INTEGER,
            min_lat REAL, min_lon REAL, max_lat REAL, max_lon REAL,
            attempts INTEGER NOT NULL DEFAULT 0, last_error TEXT,
            fetched_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    db.execute(
        """CREATE TABLE IF NOT EXISTS explorer_tiles (
            z INTEGER NOT NULL, x INTEGER NOT NULL, y INTEGER NOT NULL,
            first_activity_id TEXT NOT NULL, first_date TEXT NOT NULL, last_date TEXT NOT NULL,
            visit_count INTEGER NOT NULL, PRIMARY KEY (z, x, y))""")
    db.execute(
        """CREATE TABLE IF NOT EXISTS activity_explorer (
            activity_id TEXT PRIMARY KEY, start_date TEXT NOT NULL, tiles_visited INTEGER NOT NULL,
            new_tiles INTEGER NOT NULL, total_after INTEGER NOT NULL,
            max_square_after INTEGER NOT NULL, cluster_after INTEGER NOT NULL)""")
    db.execute(
        """CREATE TABLE IF NOT EXISTS privacy_zones (
            zone_id INTEGER PRIMARY KEY AUTOINCREMENT, lat REAL NOT NULL, lon REAL NOT NULL,
            radius_m INTEGER NOT NULL CHECK (radius_m BETWEEN 100 AND 5000), label TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")


def _m10_sleep_times(db: sqlite3.Connection) -> None:
    """Bedtime and wake time ("HH:MM" local). NORMALIZER_VERSION 3 fills them from the stored raw payloads."""
    _add_column(db, "daily_metrics", "sleep_start_local", "TEXT")
    _add_column(db, "daily_metrics", "sleep_end_local", "TEXT")


Migration = tuple[int, str, Callable[[sqlite3.Connection], None]]

MIGRATIONS: list[Migration] = [
    (1, "baseline schema", _m1_baseline),
    (2, "extended activity and wellness columns", _m2_columns),
    (3, "daily steps, journal entries and sync state", _m3_tables),
    (4, "home location for the expedition", _m4_home),
    (5, "predictions inbox for the ML service", _m5_predictions),
    (6, "secrets entered in the app", _m6_secrets),
    (7, "hourly weather at home", _m7_weather),
    (8, "weekly reports", _m8_weekly_reports),
    (9, "GPS tracks and explorer tiles", _m9_explorer),
    (10, "bedtime and wake time", _m10_sleep_times),
]
LATEST_VERSION = MIGRATIONS[-1][0]


def schema_version(db: sqlite3.Connection) -> int:
    return int(db.execute("PRAGMA user_version").fetchone()[0])


def backup_database(db: sqlite3.Connection, path: Path, from_version: int) -> Path:
    backup_dir = path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / f"{path.stem}-v{from_version}-{datetime.now():%Y%m%d%H%M%S}.sqlite3"
    with sqlite3.connect(target) as dest:
        db.backup(dest)
    dest.close()
    backups = sorted(backup_dir.glob(f"{path.stem}-v*.sqlite3"))
    for old in backups[:-BACKUPS_TO_KEEP]:
        old.unlink(missing_ok=True)
    return target


def migrate(path: Path) -> int:
    """Bring the database at ``path`` to ``LATEST_VERSION`` and return the resulting version."""
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, isolation_level=None)
    try:
        current = schema_version(db)
        pending = [m for m in MIGRATIONS if m[0] > current]
        if not pending:
            return current
        has_tables = db.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0] > 0
        if has_tables:
            target = backup_database(db, path, current)
            logger.info("database backed up before migration", extra={"migration": current, "backup": target.name})
        for version, description, apply in pending:
            db.execute("BEGIN IMMEDIATE")
            try:
                apply(db)
                db.execute(f"PRAGMA user_version = {int(version)}")
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                logger.error("migration failed", extra={"migration": version})
                raise
            logger.info(f"migration applied: {description}", extra={"migration": version})
        return pending[-1][0]
    finally:
        db.close()
