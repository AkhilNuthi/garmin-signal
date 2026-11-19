"""Predictions inbox: the ML service posts forecasts here and the UI reads them back.

Writes need ``Authorization: Bearer <ML_INGEST_TOKEN>``; with no token configured the
inbox is closed. Reads are open, like the rest of this local API.
"""
from __future__ import annotations

import hmac
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException

from .. import config, repository
from ..database import connection
from ..observability import logger
from .schemas import PredictionBatch

router = APIRouter(prefix="/api/v1/predictions", tags=["ml"])


def _authorise(authorization: str | None) -> None:
    token = config.ml_ingest_token()
    if not token:
        raise HTTPException(status_code=503, detail="Prediction ingest is disabled: set ML_INGEST_TOKEN.")
    scheme, _, supplied = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(supplied.encode(), token.encode()):
        raise HTTPException(status_code=401, detail="Invalid or missing ingest token.")


@router.post("")
def ingest(batch: PredictionBatch, authorization: Annotated[str | None, Header()] = None) -> dict[str, Any]:
    _authorise(authorization)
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
