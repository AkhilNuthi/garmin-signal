"""Garmin → SQLite synchronisation.

* Incremental by default: each stream resumes from its last synced date minus an
  overlap (sleep/HRV finalise the next morning, activities get edited).
* Every chunk commits on its own, so a failure keeps completed work and the next
  run resumes where it stopped.
* A missing endpoint (404) skips only that source; stored data is never erased.
"""
from __future__ import annotations

import functools
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from .. import repository
from ..database import connection
from ..garmin import GarminApiError, GarminClient, iter_chunks
from ..observability import logger
from . import normalize as norm

DEFAULT_DAYS = 90
OVERLAP_DAYS = 3
STREAMS = ("activities", "wellness", "vo2max")
STEPS_STREAM = "steps"


class SyncInProgress(RuntimeError):
    pass


class BackfillNotConfigured(ValueError):
    pass


_lock = threading.Lock()


@dataclass
class StreamReport:
    stream: str
    start: str
    end: str
    rows: int = 0
    skipped_sources: list[str] = field(default_factory=list)
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"stream": self.stream, "from": self.start, "to": self.end, "rows": self.rows,
                "skipped_sources": self.skipped_sources, "error": self.error}


def _window(state: dict[str, Any] | None, *, full: bool, days: int, today: date) -> date:
    if full or not state or not state.get("last_synced_date"):
        return today - timedelta(days=days - 1)
    resume = date.fromisoformat(state["last_synced_date"]) - timedelta(days=OVERLAP_DAYS)
    return max(min(resume, today), today - timedelta(days=730))


def _guarded(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Allow only one sync or backfill at a time (single-user app, single SQLite writer)."""
    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if not _lock.acquire(blocking=False):
            raise SyncInProgress("A Garmin sync is already running. Try again when it finishes.")
        try:
            return fn(*args, **kwargs)
        finally:
            _lock.release()
    return wrapper


@_guarded
def run_sync(client: GarminClient, *, today: date, full: bool = False, days: int = DEFAULT_DAYS) -> dict[str, Any]:
    with connection() as db:
        state = repository.get_sync_state(db)
    reports = [
        _sync_activities(client, _window(state.get("activities"), full=full, days=days, today=today), today),
        _sync_wellness(client, _window(state.get("wellness"), full=full, days=days, today=today), today),
        _sync_vo2max(client, _window(state.get("vo2max"), full=full, days=days, today=today), today),
    ]
    by_stream = {r.stream: r for r in reports}
    logger.info("Garmin sync completed", extra={"activities": by_stream["activities"].rows, "daily_records": by_stream["wellness"].rows})
    return {
        "status": "synced",
        "activities": by_stream["activities"].rows,
        "daily_records": by_stream["wellness"].rows,
        "streams": [r.as_dict() for r in reports],
    }


def _sync_activities(client: GarminClient, start: date, today: date) -> StreamReport:
    report = StreamReport("activities", start.isoformat(), today.isoformat())
    rows = [a for raw in client.activities(start, today) if (a := norm.normalize_activity(raw))]
    with connection() as db:
        report.rows = repository.upsert_activities(db, rows)
        repository.record_sync(db, "activities", synced_through=today.isoformat(), rows=report.rows)
    return report


def _sync_wellness(client: GarminClient, start: date, today: date) -> StreamReport:
    report = StreamReport("wellness", start.isoformat(), today.isoformat())
    days_written: set[str] = set()
    for chunk_start, chunk_end in iter_chunks(start, today):
        per_day: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
        for source, fetch in client.wellness_sources().items():
            try:
                rows = fetch(chunk_start, chunk_end)
            except GarminApiError as exc:
                # A device or account may not provide every wellness metric.
                if exc.status_code == 404:
                    if source not in report.skipped_sources:
                        report.skipped_sources.append(source)
                    continue
                raise
            for day, payload in norm.group_by_day(rows).items():
                per_day[day][source] = payload
        with connection() as db:
            for day, payloads in sorted(per_day.items()):
                repository.upsert_daily(db, day, payloads)
            repository.record_sync(db, "wellness", synced_through=chunk_end.isoformat(), rows=len(per_day))
        days_written.update(per_day)
    report.rows = len(days_written)
    return report


def _sync_vo2max(client: GarminClient, start: date, today: date) -> StreamReport:
    """VO2 max is optional (not every device/activity produces it); failures never fail the sync."""
    report = StreamReport("vo2max", start.isoformat(), today.isoformat())
    try:
        for chunk_start, chunk_end in iter_chunks(start, today):
            grouped = norm.group_by_day(client.vo2max(chunk_start, chunk_end))
            with connection() as db:
                for day, payload in sorted(grouped.items()):
                    repository.upsert_daily(db, day, {"vo2max": payload})
                repository.record_sync(db, "vo2max", synced_through=chunk_end.isoformat(), rows=len(grouped))
            report.rows += len(grouped)
    except GarminApiError as exc:
        report.error = str(exc)
        if exc.status_code == 404:
            report.skipped_sources.append("vo2max")
        with connection() as db:
            repository.record_sync(db, "vo2max", error=str(exc))
        logger.warning("VO2 max sync skipped", extra={"stream": "vo2max", "status_code": exc.status_code})
    return report


@_guarded
def run_steps_backfill(client: GarminClient, *, today: date, start: date | None = None, pause: float = 0.2,
                       sleep: Callable[[float], None] | None = None) -> dict[str, Any]:
    """Fetch lightweight daily step totals from the journey start date up to today.

    Chunks whose days are all stored already are skipped, except the most recent
    ``OVERLAP_DAYS`` which may still change.
    """
    with connection() as db:
        if start is None:
            configured = repository.get_preferences(db).get("journey_start_date")
            if not configured:
                raise BackfillNotConfigured("Set the date you started wearing your watch first.")
            start = date.fromisoformat(configured)
        known = repository.step_dates(db, start.isoformat(), today.isoformat())
    fresh_after = today - timedelta(days=OVERLAP_DAYS)
    fetched = skipped = written = 0
    for chunk_start, chunk_end in iter_chunks(start, today):
        span = [(chunk_start + timedelta(days=n)).isoformat() for n in range((chunk_end - chunk_start).days + 1)]
        if chunk_end < fresh_after and all(day in known for day in span):
            skipped += 1
            continue
        if fetched:
            (sleep or time.sleep)(pause)  # be gentle with an undocumented rate limit
        rows = [r for raw in client.daily_steps(chunk_start, chunk_end) if isinstance(raw, dict) and (r := norm.normalize_step_day(raw))]
        with connection() as db:
            written += repository.upsert_step_days(db, rows, "steps_stats")
            repository.record_sync(db, STEPS_STREAM, synced_through=chunk_end.isoformat(), rows=len(rows))
        fetched += 1
        logger.info("steps chunk synced", extra={"stream": STEPS_STREAM, "chunk_from": chunk_start.isoformat(), "chunk_to": chunk_end.isoformat(), "rows": len(rows)})
    with connection() as db:
        coverage = len(repository.step_dates(db, start.isoformat(), today.isoformat()))
    return {
        "from": start.isoformat(), "to": today.isoformat(), "chunks_fetched": fetched, "chunks_skipped": skipped,
        "days_written": written, "coverage_days": coverage, "total_days": (today - start).days + 1,
    }
