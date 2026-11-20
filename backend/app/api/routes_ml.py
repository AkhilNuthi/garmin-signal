"""Bearer-token endpoints for the ML worker (they stay reachable when the app password is on)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from .. import clock, settings_store
from ..services.datasource import get_source
from .deps import MLToken
from .routes_journey import journey

router = APIRouter(prefix="/api/v1", tags=["ml"], dependencies=[MLToken])


@router.get("/ml/config")
def ml_config() -> dict[str, bool]:
    return {"enabled": settings_store.forecasts_enabled()}


@router.get("/journey")
def live_journey() -> dict[str, Any]:
    """The live expedition view (same body as ``/api/journey?mode=live``) for the steps ETA model."""
    return journey(get_source("live", clock.today()))
