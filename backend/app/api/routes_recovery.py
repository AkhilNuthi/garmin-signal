from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Query

from .. import clock
from ..services.recovery import BASELINE_DAYS, recovery_view
from .deps import Source

router = APIRouter(prefix="/api", tags=["recovery"])


@router.get("/recovery")
def recovery(source: Source, days: Annotated[int, Query(ge=7, le=365)] = 30) -> dict[str, Any]:
    today = clock.today()
    since = (today - timedelta(days=days + BASELINE_DAYS)).isoformat()
    return recovery_view(source.daily(since), days=days, today=today)
