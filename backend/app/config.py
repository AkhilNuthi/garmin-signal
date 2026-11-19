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

APP_VERSION = "0.5.0"
DEFAULT_GARMIN_API_BASE = "https://personal.connectapi.garmin.com"


def garmin_api_key() -> str:
    return os.getenv("GARMIN_PERSONAL_API_KEY", "").strip()


def garmin_api_base() -> str:
    return (os.getenv("GARMIN_API_BASE", "").strip() or DEFAULT_GARMIN_API_BASE).rstrip("/")


def database_path() -> Path:
    return Path(os.getenv("GARMIN_SIGNAL_DB", "").strip() or BASE_DIR / "data" / "garmin_signal.sqlite3")


def sync_daily_at() -> str:
    """Local time for the automatic daily sync (HH:MM), or "off"."""
    return os.getenv("SYNC_DAILY_AT", "").strip() or "06:00"


def ml_ingest_token() -> str:
    """Shared secret the ML service sends with predictions; empty disables the inbox."""
    return os.getenv("ML_INGEST_TOKEN", "").strip()


def app_timezone() -> str:
    """IANA timezone used to decide what "today" is (e.g. ``Asia/Kolkata``)."""
    return os.getenv("APP_TIMEZONE", "").strip()
