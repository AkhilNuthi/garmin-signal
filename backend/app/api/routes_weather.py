"""Weather context for workouts (opt-in; home-city weather from Open-Meteo)."""
from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Query

from .. import clock, settings_store
from ..services import weather
from .deps import Source

router = APIRouter(prefix="/api/weather", tags=["weather"])


@router.get("/activities")
def activities(source: Source, days: Annotated[int, Query(ge=7, le=730)] = 90) -> dict[str, Any]:
    today = clock.today()
    since = (today - timedelta(days=max(days, 365))).isoformat()  # sensitivity uses up to a year of runs
    demo = source.readonly
    return weather.activities_view(
        source.activities(since), source.weather(since), days=days, today=today,
        enabled=demo or settings_store.weather_enabled(), has_home=demo or source.home() is not None,
    )
