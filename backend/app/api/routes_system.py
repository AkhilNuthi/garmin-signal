from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from .. import config, repository, scheduler, settings_store
from ..database import connection
from ..garmin import GarminApiError, GarminClient
from ..llm import ollama_provider
from ..migrations import schema_version
from ..observability import logger, recent_logs
from .schemas import ConnectRequest, PreferencesPatch, SettingsResponse

router = APIRouter(prefix="/api", tags=["system"])


def _client(api_key: str) -> GarminClient:
    # Indirection so tests can substitute a fake client.
    return GarminClient(api_key=api_key)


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
            "live_configured": bool(settings_store.garmin_api_key()),
            "key_source": settings_store.garmin_key_source(),
            "sync_daily_at": settings_store.sync_daily_at(),
            "timezone": settings_store.app_timezone(),
            "check_updates": settings_store.check_updates(),
            "locked": settings_store.locked(),
            "garmin_10k_minutes": prefs.get("garmin_10k_minutes"),
            "journey_start_date": prefs.get("journey_start_date"),
            "stride_length_cm": prefs.get("stride_length_cm"),
            "schema_version": schema_version(db),
            "normalizer_version": prefs.get("normalizer_version"),
            "data_range": repository.data_range(db),
            "sync": sync,
            "forecasts": {"enabled": settings_store.forecasts_enabled(), "last_prediction_at": repository.latest_prediction_at(db)},
            "weather_enabled": settings_store.weather_enabled(),
            "tracks_enabled": settings_store.tracks_enabled(),
            "assistant": {
                "provider": settings_store.llm_provider(),
                "models": {p: settings_store.llm_model(p) for p in ("ollama", "anthropic")},
                "anthropic_key_source": settings_store.anthropic_key_source(),
                "memory_enabled": settings_store.ask_memory_enabled(),
            },
        }


def _local_model() -> str | None:
    return settings_store.llm_model("ollama") if settings_store.llm_provider() == "ollama" else None


@router.put("/preferences", response_model=SettingsResponse)
def save_preferences(payload: PreferencesPatch) -> dict[str, Any]:
    before = _local_model()
    with connection() as db:
        for key in payload.model_fields_set:
            value = getattr(payload, key)
            repository.set_preference(db, key, value.isoformat() if hasattr(value, "isoformat") else value)
    if payload.model_fields_set & {"sync_daily_at", "timezone"}:
        scheduler.reschedule()
    if before and before != _local_model():  # switched off, to Claude, or to another model: free the old one's GPU memory
        ollama_provider.unload(settings_store.ollama_url(), before)
    return settings()


@router.put("/connection", response_model=SettingsResponse)
def connect(payload: ConnectRequest) -> dict[str, Any]:
    """Check the Personal API key with Garmin, then store it locally. It is never returned."""
    try:
        _client(payload.api_key.strip()).access_token(force_refresh=True)
    except GarminApiError as exc:
        logger.warning("Garmin key check failed", extra={"status_code": exc.status_code})
        status = 400 if exc.status_code in (400, 401, 403) else 502
        raise HTTPException(status_code=status, detail=str(exc)) from exc
    with connection() as db:
        settings_store.save_garmin_api_key(db, payload.api_key)
    logger.info("Garmin key saved from the app")
    return settings()


@router.delete("/connection", response_model=SettingsResponse)
def disconnect() -> dict[str, Any]:
    """Forget the key entered in the app (a GARMIN_PERSONAL_API_KEY in the environment then applies again). Synced data stays."""
    with connection() as db:
        settings_store.clear_garmin_api_key(db)
    return settings()


@router.get("/logs")
def app_logs(
    limit: int = Query(default=100, ge=1, le=200),
    level: str | None = Query(default=None, pattern="^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$"),
) -> dict[str, Any]:
    return {"entries": recent_logs(limit=limit, level=level)}
