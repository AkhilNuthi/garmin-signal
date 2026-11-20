"""One-click backup and restore of the local SQLite database.

* A backup is a consistent snapshot (SQLite backup API) with the ``secrets`` table emptied:
  the Garmin key never leaves this machine inside a download.
* A restore validates the uploaded file, keeps a safety copy of the current database, carries the
  current secrets over (so the Garmin connection survives), swaps the file atomically and migrates it.
"""
from __future__ import annotations

import os
import sqlite3
import tempfile
import time
from pathlib import Path
from typing import Any

from .. import database, migrations, repository
from ..observability import logger
from . import sync as sync_service

SQLITE_HEADER = b"SQLite format 3\x00"
CORE_TABLES = {"activities", "daily_metrics", "preferences"}
SIDE_FILES = ("-journal", "-wal", "-shm")


class InvalidBackup(ValueError):
    pass


def create_backup() -> Path:
    """Write a snapshot without secrets to a temporary file; the caller deletes it."""
    fd, name = tempfile.mkstemp(prefix="signal-backup-", suffix=".sqlite3")
    os.close(fd)
    target = Path(name)
    try:
        source = sqlite3.connect(database.DB_PATH)
        dest = sqlite3.connect(target)
        try:
            source.backup(dest)
            if "secrets" in _tables(dest):
                dest.execute("DELETE FROM secrets")
                dest.commit()
            dest.execute("VACUUM")  # drop the freed pages so deleted secrets leave no trace in the file
        finally:
            dest.close()
            source.close()
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    logger.info("backup created")
    return target


def restore_backup(candidate: Path) -> dict[str, Any]:
    """Replace the live database with ``candidate`` (a file in the database directory, consumed)."""
    try:
        restored_version = _validate(candidate)
        if not sync_service._lock.acquire(blocking=False):
            raise sync_service.SyncInProgress("A Garmin sync is running. Try the restore again when it finishes.")
        try:
            safety = _swap(candidate)
        finally:
            sync_service._lock.release()
    finally:
        _remove_with_side_files(candidate)
    database.init_db()  # migrates an older backup and re-derives columns if needed
    with database.connection() as db:
        summary = {"schema_version": migrations.schema_version(db), "restored_from_version": restored_version,
                   "data_range": repository.data_range(db), "safety_copy": safety.name if safety else None}
    logger.info("backup restored", extra={"migration": restored_version, "backup": summary["safety_copy"]})
    return summary


def _tables(db: sqlite3.Connection) -> set[str]:
    return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _validate(path: Path) -> int:
    with path.open("rb") as handle:
        if handle.read(len(SQLITE_HEADER)) != SQLITE_HEADER:
            raise InvalidBackup("This file is not a Signal backup.")
    db = sqlite3.connect(path)
    try:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise InvalidBackup("This backup file is damaged and can't be restored.")
        version = migrations.schema_version(db)
        if version > migrations.LATEST_VERSION:
            raise InvalidBackup("This backup was made by a newer version of Signal; update first.")
        if version < 1 or CORE_TABLES - _tables(db):
            raise InvalidBackup("This file is not a Signal backup.")
    except sqlite3.DatabaseError as exc:
        raise InvalidBackup("This backup file is damaged and can't be restored.") from exc
    finally:
        db.close()
    return version


def _swap(candidate: Path) -> Path | None:
    """Keep a safety copy, carry the current secrets into ``candidate`` and move it into place."""
    live = database.DB_PATH
    secrets: list[tuple[Any, ...]] = []
    safety = None
    if live.exists():
        current = sqlite3.connect(live)
        try:
            safety = migrations.backup_database(current, live, migrations.schema_version(current))
            if "secrets" in _tables(current):
                secrets = current.execute("SELECT secret_key, value, updated_at FROM secrets").fetchall()
        finally:
            current.close()
    db = sqlite3.connect(candidate, isolation_level=None)
    try:
        migrations._m6_secrets(db)  # older backups have no secrets table yet; v6 creates it the same way
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM secrets")
        db.executemany("INSERT INTO secrets(secret_key, value, updated_at) VALUES(?,?,?)", secrets)
        db.execute("COMMIT")
        db.execute("PRAGMA journal_mode=DELETE")  # a WAL-mode upload must not leave -wal/-shm files behind
    finally:
        db.close()
    # Leftover journal files of the old database would be replayed onto the new one: remove them first.
    for suffix in SIDE_FILES:
        Path(f"{live}{suffix}").unlink(missing_ok=True)
    _replace(candidate, live)
    return safety


def _replace(source: Path, target: Path, attempts: int = 20) -> None:
    """``os.replace`` is atomic; on Windows it fails while another handle has the file open, so retry briefly."""
    for attempt in range(attempts):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.1)


def _remove_with_side_files(path: Path) -> None:
    for suffix in ("", *SIDE_FILES):
        Path(f"{path}{suffix}").unlink(missing_ok=True)
