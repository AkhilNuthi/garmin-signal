from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query

from .. import clock
from ..services.training import training_view
from .deps import Source

router = APIRouter(prefix="/api", tags=["training"])


@router.get("/training")
def training(source: Source, days: Annotated[int, Query(ge=7, le=730)] = 90, sport: str | None = None) -> dict[str, Any]:
    return training_view(
        source.activities(), source.daily(), source.results(), source.preferences(),
        days=days, sport=sport, today=clock.today(),
    )
