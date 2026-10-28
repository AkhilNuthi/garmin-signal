from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any


LOG_FILE = Path(os.getenv(
    "GARMIN_SIGNAL_LOG_FILE",
    str(Path(__file__).resolve().parent.parent / "logs" / "app.log"),
))


class JsonLogFormatter(logging.Formatter):
    """Emit predictable, privacy-conscious JSON Lines for local diagnostics."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key in ("request_id", "method", "route", "status_code", "duration_ms", "error_type", "activities", "daily_records"):
            value = getattr(record, key, None)
            if value is not None:
                entry[key] = value
        return json.dumps(entry, separators=(",", ":"), ensure_ascii=False)


logger = logging.getLogger("garmin_signal")


def configure_logging() -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    logger.handlers.clear()
    logger.setLevel(logging.INFO)
    logger.propagate = False
    formatter = JsonLogFormatter()
    file_handler = RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=5, encoding="utf-8")
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler(sys.stderr)
    console_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)


def recent_logs(limit: int = 100, level: str | None = None) -> list[dict[str, Any]]:
    if not LOG_FILE.exists():
        return []
    entries: list[dict[str, Any]] = []
    with LOG_FILE.open("r", encoding="utf-8") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and (not level or row.get("level", "").upper() == level.upper()):
                entries.append(row)
    return entries[-limit:]
