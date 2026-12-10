"""Environment-backed settings.

Values are read on access rather than cached at import so tests (and a restarted
API) always observe the current environment.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
# Never override variables that are already set (tests and containers rely on this).
load_dotenv(BASE_DIR / ".env", override=False)

APP_VERSION = "0.10.0"
DEFAULT_GARMIN_API_BASE = "https://personal.connectapi.garmin.com"


def garmin_api_key() -> str:
    return os.getenv("GARMIN_PERSONAL_API_KEY", "").strip()


def garmin_api_base() -> str:
    return (os.getenv("GARMIN_API_BASE", "").strip() or DEFAULT_GARMIN_API_BASE).rstrip("/")


def database_path() -> Path:
    return Path(os.getenv("GARMIN_SIGNAL_DB", "").strip() or BASE_DIR / "data" / "garmin_signal.sqlite3")


def sync_daily_at_env() -> str:
    """SYNC_DAILY_AT as set in the environment ("" when unset; see settings_store for the effective value)."""
    return os.getenv("SYNC_DAILY_AT", "").strip()


def ml_ingest_token() -> str:
    """ML_INGEST_TOKEN from the environment ("" when unset; see settings_store for the effective token)."""
    return os.getenv("ML_INGEST_TOKEN", "").strip()


def update_check_env() -> str:
    """SIGNAL_UPDATE_CHECK from the environment ("off" disables the update check; "" when unset)."""
    return os.getenv("SIGNAL_UPDATE_CHECK", "").strip().lower()


def app_timezone() -> str:
    """APP_TIMEZONE from the environment (e.g. ``Asia/Kolkata``); see settings_store for the effective value."""
    return os.getenv("APP_TIMEZONE", "").strip()


def reset_password_requested() -> bool:
    """SIGNAL_RESET_PASSWORD=1 at startup turns the app password off (forgotten-password recovery)."""
    return os.getenv("SIGNAL_RESET_PASSWORD", "").strip().lower() in ("1", "true", "yes")


def shared_dir() -> Path | None:
    """SIGNAL_SHARED_DIR: folder shared with the ML worker (holds only its token file)."""
    value = os.getenv("SIGNAL_SHARED_DIR", "").strip()
    return Path(value) if value else None


def demo_only() -> bool:
    """SIGNAL_DEMO_ONLY=1: a public showcase. Only the synthetic athlete is served and nothing can be changed."""
    return os.getenv("SIGNAL_DEMO_ONLY", "").strip().lower() in ("1", "true", "yes")
