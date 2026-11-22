"""Weekly reports: written after Monday's sync, or on demand."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Path, Query
from fastapi.concurrency import run_in_threadpool

from .. import clock, repository
from ..database import connection
from ..services import weekly
from .deps import LiveOnly, Source

router = APIRouter(prefix="/api/reports/weekly", tags=["reports"])
WeekParam = Annotated[date, Path(description="The Monday that starts the week, YYYY-MM-DD")]


def _monday(day: date) -> date:
    if day.weekday() != 0:
        raise HTTPException(status_code=422, detail="week_start must be a Monday.")
    if day > clock.today():
        raise HTTPException(status_code=422, detail="That week hasn't started yet.")
    return day


@router.get("")
def reports(source: Source, limit: Annotated[int, Query(ge=1, le=52)] = 8) -> dict[str, Any]:
    if source.readonly:  # demo: the template for recent weeks, computed on the fly (no model, nothing stored)
        last_start, _ = weekly.week_bounds(clock.today() - timedelta(days=7))
        weeks = [last_start - timedelta(days=7 * i) for i in range(min(limit, 4))]
        return {"items": [weekly.build(source, w, None) for w in weeks]}
    with connection() as db:
        return {"items": repository.list_weekly_reports(db, limit)}


@router.get("/{week_start}")
def report(source: Source, week_start: WeekParam) -> dict[str, Any]:
    _monday(week_start)
    if source.readonly:
        return weekly.build(source, week_start, None)
    with connection() as db:
        found = repository.get_weekly_report(db, week_start.isoformat())
    if not found:
        raise HTTPException(status_code=404, detail="No report for that week yet.")
    return found


@router.post("/{week_start}/regenerate", dependencies=[LiveOnly])
async def regenerate(week_start: WeekParam, use_model: bool = True) -> dict[str, Any]:
    return await run_in_threadpool(weekly.generate, _monday(week_start), use_model=use_model)
