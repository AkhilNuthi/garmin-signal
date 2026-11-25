from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from .. import clock
from ..services.achievements import achievements_view
from ..services.journey import journey_view
from .deps import Source

router = APIRouter(prefix="/api", tags=["expedition"])


@router.get("/journey")
def journey(source: Source) -> dict[str, Any]:
    return journey_view(source.step_days(), source.daily(), source.preferences(), today=clock.today(), home=source.home())


@router.get("/achievements")
def achievements(source: Source) -> dict[str, Any]:
    return achievements_view(source.activities(), source.step_days(), source.daily(), source.entries(), today=clock.today(),
                              explorer=source.explorer()["activities"])
