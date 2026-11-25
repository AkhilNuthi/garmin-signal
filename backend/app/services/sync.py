"""Garmin → SQLite synchronisation.

* Incremental by default: each stream resumes from its last synced date minus an
  overlap (sleep/HRV finalise the next morning, activities get edited).
* Every chunk commits on its own, so a failure keeps completed work and the next
  run resumes where it stopped.
* A missing endpoint (404) skips only that source; stored data is never erased.
"""
from __future__ import annotations

import contextlib
import functools
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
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
TRACKS_PER_SYNC = 20


class SyncInProgress(RuntimeError):
    pass


class BackfillNotConfigured(ValueError):
    pass


_lock = threading.Lock()


class SyncProgress:
    """What the running (or last) sync is doing, for the progress bar. Thread-safe snapshots."""

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._state: dict[str, Any] = {"running": False, "stages": [], "error": None, "result": None,
                                       "started_at": None, "finished_at": None}

    def begin(self) -> None:
        with self._guard:
            self._state = {"running": True, "stages": [], "error": None, "result": None,
                           "started_at": _now_iso(), "finished_at": None}

    def plan(self, stage: str, total: int) -> None:
        with self._guard:
            self._state["stages"] = [s for s in self._state["stages"] if s["name"] != stage] + [{"name": stage, "done": 0, "total": total}]

    def tick(self, stage: str) -> None:
        with self._guard:
            for s in self._state["stages"]:
                if s["name"] == stage:
                    s["done"] = min(s["done"] + 1, s["total"])

    def finish(self, *, result: dict[str, Any] | None = None, error: str | None = None) -> None:
        with self._guard:
            self._state.update(running=False, result=result, error=error, finished_at=_now_iso())

    def snapshot(self) -> dict[str, Any]:
        with self._guard:
            return {**self._state, "stages": [dict(s) for s in self._state["stages"]]}


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


progress = SyncProgress()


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
    starts = {stream: _window(state.get(stream), full=full, days=days, today=today) for stream in STREAMS}
    progress.plan("activities", 1)
    for stream in ("wellness", "vo2max"):
        progress.plan(stream, len(list(iter_chunks(starts[stream], today))))
    reports = [
        _sync_activities(client, starts["activities"], today),
        _sync_wellness(client, starts["wellness"], today),
        _sync_vo2max(client, starts["vo2max"], today),
    ]
    if tracks_report := _sync_tracks(client, today):
        reports.append(tracks_report)
    if weather_report := sync_weather(today):
        reports.append(weather_report)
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
    progress.tick("activities")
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
        progress.tick("wellness")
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
            progress.tick("vo2max")
    except GarminApiError as exc:
        report.error = str(exc)
        if exc.status_code == 404:
            report.skipped_sources.append("vo2max")
        with connection() as db:
            repository.record_sync(db, "vo2max", error=str(exc))
        logger.warning("VO2 max sync skipped", extra={"stream": "vo2max", "status_code": exc.status_code})
    return report


def _sync_tracks(client: GarminClient, today: date, *, limit: int = TRACKS_PER_SYNC, pause: float = 1.0,
                 sleep: Callable[[float], None] = time.sleep) -> StreamReport | None:
    """Fetch up to ``limit`` missing GPS tracks, newest first. Never fails the sync; a 429 stops it until next time."""
    from .. import settings_store
    from . import explorer, tracks

    if not settings_store.tracks_enabled():
        return None
    with connection() as db:
        pending = repository.tracks_pending(db, limit)
    if not pending:
        return None
    report = StreamReport("tracks", today.isoformat(), today.isoformat())
    progress.plan("tracks", len(pending))
    for index, activity_id in enumerate(pending):
        if index:
            sleep(pause)  # be gentle with an undocumented rate limit
        try:
            track = tracks.build_track(client.activity_details(activity_id))
        except GarminApiError as exc:
            if exc.status_code == 429:
                report.error = str(exc)
                with connection() as db:
                    repository.record_sync(db, "tracks", error=str(exc))
                logger.warning("track sync rate limited", extra={"stream": "tracks", "fetched": report.rows})
                break
            status = "unavailable" if exc.status_code == 404 else "error"
            with connection() as db:
                repository.record_track_failure(db, activity_id, status, str(exc))
            progress.tick("tracks")
            continue
        except (ValueError, TypeError, KeyError) as exc:
            with connection() as db:
                repository.record_track_failure(db, activity_id, "error", f"Unreadable track ({type(exc).__name__})")
            progress.tick("tracks")
            continue
        with connection() as db:
            repository.upsert_track(db, activity_id, track)
        report.rows += 1
        progress.tick("tracks")
    with connection() as db:
        if not report.error:
            repository.record_sync(db, "tracks", synced_through=today.isoformat(), rows=report.rows)
        if report.rows:
            explorer.rebuild(db)
    return report


def sync_weather(today: date, *, get: Any = None) -> StreamReport | None:
    """Hourly home-city weather from Open-Meteo, when switched on. A failure is logged, never raised."""
    from .. import settings_store
    from . import weather

    if not settings_store.weather_enabled():
        return None
    with connection() as db:
        home = repository.get_home(db)
        last = repository.last_weather_date(db)
        first_activity = db.execute("SELECT MIN(start_date) FROM activities").fetchone()[0]
    if not home or home.get("lat") is None:
        return None
    floor = today - timedelta(days=730)
    if last:
        start = date.fromisoformat(last) - timedelta(days=2)
    else:
        start = date.fromisoformat(first_activity) if first_activity else today - timedelta(days=DEFAULT_DAYS)
    start = max(start, floor)
    report = StreamReport("weather", start.isoformat(), today.isoformat())
    try:
        kwargs = {"get": get} if get else {}
        rows = weather.fetch(home["lat"], home["lon"], start, today, today=today, timezone=settings_store.app_timezone() or "auto", **kwargs)
        with connection() as db:
            report.rows = repository.upsert_weather(db, rows)
            repository.record_sync(db, "weather", synced_through=today.isoformat(), rows=report.rows)
    except weather.WeatherError as exc:
        report.error = str(exc)
        report.skipped_sources.append("weather")
        with connection() as db:
            repository.record_sync(db, "weather", error=str(exc))
        logger.warning("weather sync skipped", extra={"stream": "weather", "error_type": type(exc).__name__})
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
    chunks = list(iter_chunks(start, today))
    progress.plan(STEPS_STREAM, len(chunks))
    for chunk_start, chunk_end in chunks:
        span = [(chunk_start + timedelta(days=n)).isoformat() for n in range((chunk_end - chunk_start).days + 1)]
        if chunk_end < fresh_after and all(day in known for day in span):
            skipped += 1
            progress.tick(STEPS_STREAM)
            continue
        if fetched:
            (sleep or time.sleep)(pause)  # be gentle with an undocumented rate limit
        rows = [r for raw in client.daily_steps(chunk_start, chunk_end) if isinstance(raw, dict) and (r := norm.normalize_step_day(raw))]
        with connection() as db:
            written += repository.upsert_step_days(db, rows, "steps_stats")
            repository.record_sync(db, STEPS_STREAM, synced_through=chunk_end.isoformat(), rows=len(rows))
        fetched += 1
        progress.tick(STEPS_STREAM)
        logger.info("steps chunk synced", extra={"stream": STEPS_STREAM, "chunk_from": chunk_start.isoformat(), "chunk_to": chunk_end.isoformat(), "rows": len(rows)})
    with connection() as db:
        coverage = len(repository.step_dates(db, start.isoformat(), today.isoformat()))
    return {
        "from": start.isoformat(), "to": today.isoformat(), "chunks_fetched": fetched, "chunks_skipped": skipped,
        "days_written": written, "coverage_days": coverage, "total_days": (today - start).days + 1,
    }


def start_background(client: GarminClient, *, today: date, full: bool, days: int, steps: bool) -> None:
    """Run a sync (then, if asked and configured, the step backfill) on a thread; follow it via ``progress``.

    Raises SyncInProgress when one is already running.
    """
    if _lock.locked() or progress.snapshot()["running"]:
        raise SyncInProgress("A Garmin sync is already running. Try again when it finishes.")
    progress.begin()

    def job() -> None:
        try:
            result: dict[str, Any] = {"sync": run_sync(client, today=today, full=full, days=days)}
            if steps:
                with contextlib.suppress(BackfillNotConfigured):
                    result["steps"] = run_steps_backfill(client, today=today)
            progress.finish(result=result)
        except (GarminApiError, SyncInProgress) as exc:
            progress.finish(error=str(exc))
        except Exception as exc:  # never leave the bar spinning forever
            logger.exception("background sync crashed")
            progress.finish(error=f"Sync stopped unexpectedly ({type(exc).__name__}). Details are in the app log.")

    threading.Thread(target=job, name="garmin-sync", daemon=True).start()
