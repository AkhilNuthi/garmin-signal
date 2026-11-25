from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from . import config

# Module attribute (not a function) so tests can monkeypatch it.
DB_PATH: Path = config.database_path()


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    """Open a connection that commits on success and rolls back on error."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys = ON")
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db() -> None:
    """Apply pending schema migrations, then re-derive columns if the normalizer changed."""
    from . import repository
    from .migrations import migrate

    migrate(DB_PATH)
    from .services import explorer

    with connection() as db:
        repository.reprocess_if_outdated(db)
        explorer.rebuild_if_outdated(db)


def json_load(value: str | None, fallback: Any = None) -> Any:
    if not value:
        return fallback
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return fallback
