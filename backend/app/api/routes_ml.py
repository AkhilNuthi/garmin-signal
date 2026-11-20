"""What the ML worker polls to learn whether it should run (the Settings toggle)."""
from __future__ import annotations

from fastapi import APIRouter

from .. import settings_store
from .deps import MLToken

router = APIRouter(prefix="/api/v1/ml", tags=["ml"], dependencies=[MLToken])


@router.get("/config")
def ml_config() -> dict[str, bool]:
    return {"enabled": settings_store.forecasts_enabled()}
