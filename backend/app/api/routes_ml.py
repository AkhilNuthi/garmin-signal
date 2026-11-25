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
    """The live expedition view (as ``/api/journey?mode=live``) for the steps ETA model, minus home coordinates."""
    body = journey(get_source("live", clock.today()))
    if isinstance(body.get("home"), dict):
        body["home"] = {k: v for k, v in body["home"].items() if k not in ("lat", "lon")}
    return body
