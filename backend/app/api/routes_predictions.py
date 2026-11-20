"""Predictions inbox: the ML service posts forecasts here and the UI reads them back.

Writes need the ML worker's bearer token (``settings_store.ml_ingest_token``).
Reads are open, like the rest of this local API.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter

from .. import repository
from ..database import connection
from ..observability import logger
from .deps import MLToken
from .schemas import PredictionBatch

router = APIRouter(prefix="/api/v1/predictions", tags=["ml"])


@router.post("", dependencies=[MLToken])
def ingest(batch: PredictionBatch) -> dict[str, Any]:
    shared = {"model": batch.model, "model_version": batch.model_version, "coverage": batch.coverage,
              "baseline_skill": batch.baseline_skill}
    rows = [{**shared, **p.model_dump(), "target_date": p.target_date.isoformat()} for p in batch.predictions]
    with connection() as db:
        stored = repository.upsert_predictions(db, rows)
    logger.info("predictions stored", extra={"model": batch.model, "model_version": batch.model_version, "rows": stored})
    return {"stored": stored}


@router.get("")
def predictions(target: str | None = None, since: date | None = None) -> dict[str, Any]:
    with connection() as db:
        return {"items": repository.list_predictions(db, target, since.isoformat() if since else None)}
