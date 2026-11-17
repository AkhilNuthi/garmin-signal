from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from .. import config, repository
from ..database import connection
from ..migrations import schema_version
from ..observability import recent_logs
from .schemas import PreferencesPatch, SettingsResponse

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "garmin-signal", "version": config.APP_VERSION}


@router.get("/settings", response_model=SettingsResponse)
def settings() -> dict[str, Any]:
    with connection() as db:
        prefs = repository.get_preferences(db)
        sync = sorted(repository.get_sync_state(db).values(), key=lambda s: s["stream"])
        return {
            "version": config.APP_VERSION,
            "live_configured": bool(config.garmin_api_key()),
            "garmin_10k_minutes": prefs.get("garmin_10k_minutes"),
            "journey_start_date": prefs.get("journey_start_date"),
            "stride_length_cm": prefs.get("stride_length_cm"),
            "schema_version": schema_version(db),
            "normalizer_version": prefs.get("normalizer_version"),
            "data_range": repository.data_range(db),
            "sync": sync,
        }


@router.put("/preferences", response_model=SettingsResponse)
def save_preferences(payload: PreferencesPatch) -> dict[str, Any]:
    with connection() as db:
        for key in payload.model_fields_set:
            value = getattr(payload, key)
            repository.set_preference(db, key, value.isoformat() if hasattr(value, "isoformat") else value)
    return settings()


@router.get("/logs")
def app_logs(
    limit: int = Query(default=100, ge=1, le=200),
    level: str | None = Query(default=None, pattern="^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$"),
) -> dict[str, Any]:
    return {"entries": recent_logs(limit=limit, level=level)}
