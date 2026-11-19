"""Daily Garmin sync while the app is running.

``SYNC_DAILY_AT`` is a local time (``HH:MM``, in ``APP_TIMEZONE``), default 06:00;
``off`` disables it. It only runs when a Garmin key is configured. It reuses
``run_sync``, whose lock already stops it overlapping a manual sync.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, time, timedelta

from fastapi.concurrency import run_in_threadpool

from . import clock, config
from .garmin import GarminApiError, GarminClient
from .observability import logger
from .services import sync as sync_service


def daily_time() -> time | None:
    """The configured sync time, or None when disabled. Raises ValueError for a malformed value."""
    value = config.sync_daily_at()
    if value.lower() in ("off", "none", "disabled"):
        return None
    return time.fromisoformat(value)


def next_run(now: datetime, at: time) -> datetime:
    """The first moment at ``at`` strictly after ``now``, in ``now``'s timezone."""
    candidate = now.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
    return candidate if candidate > now else candidate + timedelta(days=1)


def sync_once() -> None:
    try:
        report = sync_service.run_sync(GarminClient(), today=clock.today())
        logger.info("scheduled sync complete", extra={"rows": sum(s["rows"] for s in report.get("streams", []))})
    except sync_service.SyncInProgress:
        logger.info("scheduled sync skipped: another sync is running")
    except GarminApiError as exc:
        logger.warning("scheduled sync failed: %s", exc, extra={"status_code": exc.status_code})


async def _run_forever(at: time) -> None:
    while True:
        now = clock.now()
        await asyncio.sleep((next_run(now, at) - now).total_seconds())
        await run_in_threadpool(sync_once)


def start() -> asyncio.Task | None:
    """Start the daily loop, or return None (and say why) when it shouldn't run."""
    if not config.garmin_api_key():
        logger.info("daily sync off: no Garmin key configured")
        return None
    try:
        at = daily_time()
    except ValueError:
        logger.warning("daily sync off: SYNC_DAILY_AT must be HH:MM or 'off'")
        return None
    if at is None:
        logger.info("daily sync off: SYNC_DAILY_AT=off")
        return None
    logger.info("daily sync scheduled", extra={"at": at.isoformat(timespec="minutes"), "next": next_run(clock.now(), at).isoformat()})
    return asyncio.create_task(_run_forever(at))
