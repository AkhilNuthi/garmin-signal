from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter

from .. import clock
from ..services.today import today_view
from .deps import Source

router = APIRouter(prefix="/api", tags=["today"])


@router.get("/today")
def today(source: Source) -> dict[str, Any]:
    now = clock.today()
    # Baselines and streaks need history; 400 days covers every rolling window used.
    since = (now - timedelta(days=400)).isoformat()
    return today_view(
        source.activities(since), source.daily(since), source.step_days(), source.entries(since),
        source.notes(), source.preferences(), today=now,
        explorer_rows=source.explorer()["activities"], tracks=source.tracks(), zones=source.privacy_zones(),
    )
