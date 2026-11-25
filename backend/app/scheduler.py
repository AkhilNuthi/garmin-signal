"""Daily Garmin sync while the app is running.

The time comes from ``SYNC_DAILY_AT`` or the app's Settings (``HH:MM`` in the app
timezone, default 06:00; ``off`` disables it). Runs are skipped while no Garmin key
is configured. It reuses ``run_sync``, whose lock stops it overlapping a manual sync.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, time, timedelta

from fastapi.concurrency import run_in_threadpool

from . import clock, settings_store
from .garmin import GarminApiError, GarminClient
from .observability import logger
from .services import sync as sync_service
from .services import weekly


def daily_time() -> time | None:
    """The configured sync time, or None when disabled. Raises ValueError for a malformed value."""
    value = settings_store.sync_daily_at()
    if value.lower() in ("off", "none", "disabled"):
        return None
    return time.fromisoformat(value)


def next_run(now: datetime, at: time) -> datetime:
    """The first moment at ``at`` strictly after ``now``, in ``now``'s timezone."""
    candidate = now.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
    return candidate if candidate > now else candidate + timedelta(days=1)


def sync_once() -> None:
    if not settings_store.garmin_api_key():
        logger.info("scheduled sync skipped: no Garmin key configured")
        return
    try:
        report = sync_service.run_sync(GarminClient(), today=clock.today())
        logger.info("scheduled sync complete", extra={"rows": sum(s["rows"] for s in report.get("streams", []))})
        weekly.generate_if_due(clock.today())  # last week's report, once; never raises
    except sync_service.SyncInProgress:
        logger.info("scheduled sync skipped: another sync is running")
    except GarminApiError as exc:
        logger.warning("scheduled sync failed: %s", exc, extra={"status_code": exc.status_code})


_loop: asyncio.AbstractEventLoop | None = None
_changed: asyncio.Event | None = None


async def _run_forever() -> None:
    """Sleep until the configured time, sync, repeat. A settings change wakes it to re-plan."""
    assert _changed is not None
    while True:
        try:
            at = daily_time()
        except ValueError:
            logger.warning("daily sync off: the sync time must be HH:MM or 'off'")
            at = None
        if at is None:
            await _changed.wait()
        else:
            now = clock.now()
            logger.info("daily sync scheduled", extra={"at": at.isoformat(timespec="minutes"), "next": next_run(now, at).isoformat()})
            try:
                await asyncio.wait_for(_changed.wait(), timeout=(next_run(now, at) - now).total_seconds())
            except TimeoutError:
                await run_in_threadpool(sync_once)
                continue
        _changed.clear()


def start() -> asyncio.Task:
    """Start the daily loop. It always runs; each run is skipped while no Garmin key is set."""
    global _loop, _changed
    _loop, _changed = asyncio.get_running_loop(), asyncio.Event()
    return asyncio.create_task(_run_forever())


def reschedule() -> None:
    """Re-plan after the sync time or timezone changed. Safe to call from any thread."""
    if _loop is not None and _changed is not None and not _loop.is_closed():
        _loop.call_soon_threadsafe(_changed.set)
