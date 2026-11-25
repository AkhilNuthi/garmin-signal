"""Versioned, read-only export of the locally synced data, for the ML service.

Rows use the same column whitelists as the rest of the API: raw Garmin payloads and
GPS coordinates are never included. Always live data (never the demo athlete).
Needs the ML worker's bearer token; the web app itself never calls it.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter

from .. import repository
from ..database import connection
from .deps import MLToken

router = APIRouter(prefix="/api/v1/export", tags=["ml"], dependencies=[MLToken])

EXPORT_VERSION = 1
DATASETS = {
    "daily": (repository.list_daily, "metric_date"),
    "activities": (repository.list_activities, "start_date"),
    "steps": (repository.list_step_days, "step_date"),
    "explorer": (repository.explorer_daily, "date"),  # counts only, never tiles or GPS
}


@router.get("/{dataset}")
def export(dataset: Literal["daily", "activities", "steps", "explorer"], since: date | None = None, until: date | None = None) -> dict[str, Any]:
    fetch, date_key = DATASETS[dataset]
    with connection() as db:
        rows = fetch(db, since.isoformat() if since else None, until.isoformat() if until else None)
    rows.sort(key=lambda r: r[date_key])
    return {"export_version": EXPORT_VERSION, "dataset": dataset, "date_key": date_key,
            "since": since, "until": until, "count": len(rows), "rows": rows}
