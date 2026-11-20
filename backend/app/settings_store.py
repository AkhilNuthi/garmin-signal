"""Settings a user can change in the app, each overridable by an environment variable.

The environment wins when set (existing ``.env`` and container setups keep working, and the
UI shows those values as locked); otherwise the value saved from the app is used.
Reads go straight to SQLite so every request sees the latest value.
"""
from __future__ import annotations

import json
import os
import secrets
import sqlite3
from pathlib import Path
from typing import Any

from . import config

GARMIN_KEY = "garmin_personal_api_key"
PASSWORD_KEY = "app_password_hash"
SESSION_KEY = "session_signing_key"


ML_TOKEN_KEY = "ml_ingest_token"
ML_TOKEN_FILE = "ml_ingest_token"
DEFAULT_SYNC_AT = "06:00"


def _read(sql: str, params: tuple[Any, ...]) -> Any:
    from . import database  # late import: clock -> settings_store -> database must not cycle at import time

    try:
        with database.connection() as db:
            row = db.execute(sql, params).fetchone()
    except sqlite3.Error:  # database not migrated yet (first start, tests)
        return None
    return row[0] if row else None


def _secret(name: str) -> str:
    return (_read("SELECT value FROM secrets WHERE secret_key=?", (name,)) or "").strip()


def _preference(name: str) -> Any:
    raw = _read("SELECT value_json FROM preferences WHERE preference_key=?", (name,))
    try:
        return json.loads(raw) if raw else None
    except json.JSONDecodeError:
        return None


# --- Garmin key ------------------------------------------------------------------------------

def garmin_api_key() -> str:
    return config.garmin_api_key() or _secret(GARMIN_KEY)


def garmin_key_source() -> str | None:
    """"env" when set by GARMIN_PERSONAL_API_KEY, "app" when entered in the app, else None."""
    if config.garmin_api_key():
        return "env"
    return "app" if _secret(GARMIN_KEY) else None


def save_garmin_api_key(db: sqlite3.Connection, value: str) -> None:
    db.execute(
        "INSERT INTO secrets(secret_key,value) VALUES(?,?) "
        "ON CONFLICT(secret_key) DO UPDATE SET value=excluded.value, updated_at=CURRENT_TIMESTAMP",
        (GARMIN_KEY, value.strip()),
    )


def clear_garmin_api_key(db: sqlite3.Connection) -> None:
    db.execute("DELETE FROM secrets WHERE secret_key=?", (GARMIN_KEY,))


# --- local password (hashing and sessions live in app.auth) ----------------------------------

def password_hash() -> str:
    """The stored scrypt hash of the app password; empty when no password is set."""
    return _secret(PASSWORD_KEY)


def save_password_hash(db: sqlite3.Connection, value: str) -> None:
    db.execute(
        "INSERT INTO secrets(secret_key,value) VALUES(?,?) "
        "ON CONFLICT(secret_key) DO UPDATE SET value=excluded.value, updated_at=CURRENT_TIMESTAMP",
        (PASSWORD_KEY, value),
    )


def clear_password(db: sqlite3.Connection) -> None:
    db.execute("DELETE FROM secrets WHERE secret_key=?", (PASSWORD_KEY,))


def session_signing_key() -> str:
    """Random key that signs session cookies. Created once and stored, so sessions survive restarts."""
    from . import database

    key = _secret(SESSION_KEY)
    if not key:
        with database.connection() as db:
            db.execute("INSERT OR IGNORE INTO secrets(secret_key,value) VALUES(?,?)", (SESSION_KEY, secrets.token_hex(32)))
        key = _secret(SESSION_KEY)
    return key


# --- ML worker token -------------------------------------------------------------------------

def ml_ingest_token() -> str:
    """Bearer token for the ML worker: ML_INGEST_TOKEN when set, else one generated once and kept in ``secrets``."""
    if token := config.ml_ingest_token() or _secret(ML_TOKEN_KEY):
        return token
    from . import database

    try:
        with database.connection() as db:  # INSERT OR IGNORE: two first requests can't end up with different tokens
            db.execute("INSERT OR IGNORE INTO secrets(secret_key,value) VALUES(?,?)", (ML_TOKEN_KEY, secrets.token_urlsafe(32)))
    except sqlite3.Error:  # database not migrated yet
        return ""
    return _secret(ML_TOKEN_KEY)


def write_ml_token_file() -> Path:
    """Write the token to SIGNAL_SHARED_DIR (else next to the database) for the worker container to read.

    Docker mounts only that folder into the worker, so the worker never sees the database or the Garmin key.

    Mode 0640: owner and group only (the worker joins the app's group in docker-compose.yml).
    Written to a temporary file and renamed, so a reader never sees a half-written token.
    """
    from . import database

    path = (config.shared_dir() or database.DB_PATH.parent) / ML_TOKEN_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{ML_TOKEN_FILE}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(ml_ingest_token())
    os.chmod(tmp, 0o640)  # os.open's mode only applies to new files; on Windows this is a no-op
    os.replace(tmp, path)
    return path


def forecasts_enabled() -> bool:
    return _preference("forecasts_enabled") is True


# --- sync time and timezone ------------------------------------------------------------------

def sync_daily_at() -> str:
    """Local time for the automatic daily sync (HH:MM), or "off"."""
    return config.sync_daily_at_env() or _preference("sync_daily_at") or DEFAULT_SYNC_AT


def app_timezone() -> str:
    """IANA timezone that decides what "today" is; empty means the machine's local zone."""
    return config.app_timezone() or _preference("timezone") or ""


def check_updates() -> bool:
    """Whether Signal may ask GitLab for a newer version (on unless turned off)."""
    if env := config.update_check_env():
        return env not in ("off", "0", "false", "no")
    return _preference("check_updates") is not False


def locked() -> dict[str, bool]:
    """Which settings the environment fixes (the app shows them read-only)."""
    return {"garmin_key": bool(config.garmin_api_key()), "sync_daily_at": bool(config.sync_daily_at_env()),
            "timezone": bool(config.app_timezone()), "check_updates": bool(config.update_check_env())}
