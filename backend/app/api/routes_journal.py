from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Response

from .. import clock, repository
from ..database import connection
from ..services import journal
from ..services.recovery import BASELINE_DAYS as READINESS_BASELINE_DAYS
from .deps import LiveOnly, Source
from .schemas import JournalEntry, JournalEntryRequest

router = APIRouter(prefix="/api/journal", tags=["journal"])

MonthParam = Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="YYYY-MM; defaults to the current month")]
DateParam = Annotated[date, Path(description="YYYY-MM-DD")]
BASELINE_DAYS = READINESS_BASELINE_DAYS + 1


@router.get("")
def month(source: Source, month: MonthParam = None) -> dict[str, Any]:
    today = clock.today()
    key = month or today.strftime("%Y-%m")
    first, last = journal.month_bounds(key)
    since = (first - timedelta(days=BASELINE_DAYS)).isoformat()
    return journal.month_view(
        key, source.activities(since, last.isoformat()), source.daily(since, last.isoformat()),
        source.step_days(first.isoformat(), last.isoformat()), source.entries(first.isoformat(), last.isoformat()), today=today,
    )


@router.get("/heatmap")
def heatmap(source: Source, metric: Literal["minutes", "load", "steps"] = "minutes",
            days: Annotated[int, Query(ge=28, le=730)] = 365) -> dict[str, Any]:
    today = clock.today()
    # Load needs all activities to calibrate the HR proxy consistently with other views.
    since = (today - timedelta(days=days - 1)).isoformat()
    return journal.heatmap(source.activities(), source.step_days(since), metric=metric, days=days, today=today)


@router.get("/{day}")
def day(source: Source, day: DateParam) -> dict[str, Any]:
    today = clock.today()
    if day > today:
        raise HTTPException(status_code=404, detail="That day hasn't happened yet.")
    key = day.isoformat()
    since = (day - timedelta(days=BASELINE_DAYS)).isoformat()
    return journal.day_view(
        key, source.activities(), source.daily(since, key), source.step_days(key, key), source.entries(key, key),
        source.notes(), today=today,
    )


@router.put("/{day}", response_model=JournalEntry, dependencies=[LiveOnly])
def save_entry(day: DateParam, payload: JournalEntryRequest) -> dict[str, Any]:
    if day > clock.today():
        raise HTTPException(status_code=422, detail="Journal entries can't be written for future days.")
    tags = list(dict.fromkeys(tag.lower() for tag in payload.tags))
    with connection() as db:
        return repository.upsert_journal_entry(db, day.isoformat(), payload.mood, payload.energy, payload.note.strip(), tags)


@router.delete("/{day}", status_code=204, dependencies=[LiveOnly])
def delete_entry(day: DateParam) -> Response:
    with connection() as db:
        if not repository.delete_journal_entry(db, day.isoformat()):
            raise HTTPException(status_code=404, detail="No journal entry for that day.")
    return Response(status_code=204)
