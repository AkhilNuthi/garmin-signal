from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from .. import clock, repository
from ..database import connection
from ..garmin import GarminApiError, GarminClient
from ..observability import logger
from ..services import sync as sync_service
from .schemas import BackgroundSyncRequest, StepsBackfillRequest, SyncRequest

router = APIRouter(prefix="/api/sync", tags=["sync"])


def _client() -> GarminClient:
    # Indirection so tests can substitute a fake client.
    return GarminClient()


def _upstream_error(exc: GarminApiError) -> HTTPException:
    cause = exc.__cause__
    category = type(cause).__name__ if cause is not None else type(exc).__name__
    logger.warning("Garmin sync failed: %s", exc, extra={"error_type": category, "status_code": exc.status_code})
    return HTTPException(status_code=502, detail=str(exc))


@router.post("")
def sync(payload: SyncRequest) -> dict[str, Any]:
    try:
        return sync_service.run_sync(_client(), today=clock.today(), full=payload.full, days=payload.days)
    except sync_service.SyncInProgress as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except GarminApiError as exc:
        raise _upstream_error(exc) from exc


@router.post("/steps")
def steps_backfill(payload: StepsBackfillRequest) -> dict[str, Any]:
    try:
        return sync_service.run_steps_backfill(_client(), today=clock.today(), start=payload.start_date)
    except sync_service.SyncInProgress as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except sync_service.BackfillNotConfigured as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except GarminApiError as exc:
        raise _upstream_error(exc) from exc


@router.post("/start", status_code=202)
def start(payload: BackgroundSyncRequest) -> dict[str, Any]:
    """Start a sync in the background (used by onboarding); poll ``/api/sync/progress``."""
    try:
        sync_service.start_background(_client(), today=clock.today(), full=payload.full, days=payload.days, steps=payload.steps)
    except sync_service.SyncInProgress as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return sync_service.progress.snapshot()


@router.get("/progress")
def progress() -> dict[str, Any]:
    return sync_service.progress.snapshot()


@router.get("/status")
def sync_status() -> dict[str, Any]:
    with connection() as db:
        return {"streams": sorted(repository.get_sync_state(db).values(), key=lambda s: s["stream"]),
                "data_range": repository.data_range(db)}
