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
    """The key entered in the app wins over GARMIN_PERSONAL_API_KEY, so it can always be fixed from Settings."""
    return _secret(GARMIN_KEY) or config.garmin_api_key()


def garmin_key_source() -> str | None:
    """"app" when entered in the app, "env" when only GARMIN_PERSONAL_API_KEY is set, else None."""
    if _secret(GARMIN_KEY):
        return "app"
    return "env" if config.garmin_api_key() else None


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


# --- AI assistants (MCP token, language model) -----------------------------------------------

AGENT_TOKEN_KEY = "agent_token"
ANTHROPIC_KEY = "anthropic_api_key"
LLM_PROVIDERS = ("ollama", "anthropic", "off")
DEFAULT_LLM_PROVIDER = "ollama"
# Ollama models offered in Settings: (key, model, label, what it needs). The compact model is Signal's fine-tuned planner.
COMPACT_MODEL = "signal-ask:0.1"
# Not on a registry yet: Ollama can't pull it, so Settings says how to build it instead of offering a download.
COMPACT_PUBLISHED = False
COMPACT_BUILD = "Build it with the garmin-signal-ml repo (ask_model/README.md), or pick the Large model."
MODEL_PRESETS = (
    ("compact", COMPACT_MODEL, "Compact (recommended)", "About 300 MB of memory, no GPU needed. Answers questions about your data.",
     COMPACT_PUBLISHED),
    ("large", "qwen3:8b", "Large", "About 6 GB; needs an 8 GB GPU. Also answers general questions in its own words.", True),
)
DEFAULT_MODELS = {"ollama": COMPACT_MODEL, "anthropic": "claude-opus-5-5"}


def get_model_hint(model: str) -> str:
    """How to get a local model that isn't downloaded yet."""
    if model == COMPACT_MODEL and not COMPACT_PUBLISHED:
        return COMPACT_BUILD
    return f"Run `ollama pull {model}`"


def _put_secret(db: sqlite3.Connection, name: str, value: str) -> None:
    db.execute(
        "INSERT INTO secrets(secret_key,value) VALUES(?,?) "
        "ON CONFLICT(secret_key) DO UPDATE SET value=excluded.value, updated_at=CURRENT_TIMESTAMP",
        (name, value),
    )


def agent_token() -> str:
    """Bearer token for MCP clients (/mcp). Separate from the ML token so either can be rotated alone."""
    if token := _secret(AGENT_TOKEN_KEY):
        return token
    from . import database

    try:
        with database.connection() as db:
            db.execute("INSERT OR IGNORE INTO secrets(secret_key,value) VALUES(?,?)", (AGENT_TOKEN_KEY, secrets.token_urlsafe(32)))
    except sqlite3.Error:  # database not migrated yet
        return ""
    return _secret(AGENT_TOKEN_KEY)


def rotate_agent_token() -> str:
    from . import database

    with database.connection() as db:
        _put_secret(db, AGENT_TOKEN_KEY, secrets.token_urlsafe(32))
    return _secret(AGENT_TOKEN_KEY)


def anthropic_api_key() -> str:
    return os.getenv("ANTHROPIC_API_KEY", "").strip() or _secret(ANTHROPIC_KEY)


def anthropic_key_source() -> str | None:
    """"env" when ANTHROPIC_API_KEY is set, "app" when entered in Settings, else None."""
    if os.getenv("ANTHROPIC_API_KEY", "").strip():
        return "env"
    return "app" if _secret(ANTHROPIC_KEY) else None


def save_anthropic_api_key(db: sqlite3.Connection, value: str) -> None:
    _put_secret(db, ANTHROPIC_KEY, value.strip())


def clear_anthropic_api_key(db: sqlite3.Connection) -> None:
    db.execute("DELETE FROM secrets WHERE secret_key=?", (ANTHROPIC_KEY,))


def llm_provider() -> str:
    """"ollama" (default, stays on this computer), "anthropic" (opt-in) or "off". LLM_PROVIDER in the environment wins."""
    value = os.getenv("LLM_PROVIDER", "").strip().lower() or _preference("llm_provider") or DEFAULT_LLM_PROVIDER
    return value if value in LLM_PROVIDERS else DEFAULT_LLM_PROVIDER


def llm_model(provider: str) -> str:
    """The model for ``provider``: LLM_MODEL, else the saved ``<provider>_model`` preference, else the default."""
    saved = _preference(f"{provider}_model")
    return os.getenv("LLM_MODEL", "").strip() or (saved.strip() if isinstance(saved, str) and saved.strip() else DEFAULT_MODELS.get(provider, ""))


def ollama_url() -> str:
    # 127.0.0.1, not localhost: on Windows localhost tries IPv6 first and waits 2 s per request.
    return (os.getenv("OLLAMA_URL", "").strip() or "http://127.0.0.1:11434").rstrip("/")


ASK_ENGINES = ("auto", "compact", "agent")


def ask_engine() -> str:
    """"auto" (compact engine for tiny local models, else the agent), "compact" or "agent". ASK_ENGINE wins."""
    value = os.getenv("ASK_ENGINE", "").strip().lower() or _preference("ask_engine") or "auto"
    return value if value in ASK_ENGINES else "auto"


DEFAULT_ASK_MEMORY = False  # see "Learning from feedback" in docs/AI_ARCHITECTURE.md for the eval behind this


def ask_memory_enabled() -> bool:
    """Whether Ask reuses lookups from answers you rated up. ASK_MEMORY in the environment wins over the setting."""
    env = os.getenv("ASK_MEMORY", "").strip().lower()
    if env:
        return env in ("1", "true", "yes", "on")
    saved = _preference("ask_memory_enabled")
    return saved if isinstance(saved, bool) else DEFAULT_ASK_MEMORY


def weather_enabled() -> bool:
    return _preference("weather_enabled") is True


def tracks_enabled() -> bool:
    """GPS track download is on unless switched off (tracks never leave the local database)."""
    return _preference("tracks_enabled") is not False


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
    return {"garmin_key": False, "sync_daily_at": bool(config.sync_daily_at_env()),
            "timezone": bool(config.app_timezone()), "check_updates": bool(config.update_check_env())}
