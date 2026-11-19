from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Response
from fastapi.concurrency import run_in_threadpool

from .. import repository
from ..database import connection
from ..observability import logger
from ..services import geo
from .deps import LiveOnly, Source
from .schemas import HomeRequest

router = APIRouter(prefix="/api/home", tags=["expedition"])


@router.get("")
def get_home(source: Source) -> dict[str, Any]:
    """Home location with simplified city, state and country outlines for the globe."""
    return {"home": source.home(outlines=True)}


@router.put("", dependencies=[LiveOnly])
async def set_home(payload: HomeRequest) -> dict[str, Any]:
    """One-time OpenStreetMap lookup (three requests, about 4 s); the result is stored locally."""
    try:
        home = await run_in_threadpool(geo.lookup, payload.query)
    except geo.GeoLookupError as exc:
        logger.warning("home lookup failed", extra={"status": exc.status})
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    with connection() as db:
        repository.set_home(db, home)
        stored = repository.get_home(db, outlines=True)
    logger.info("home location saved", extra={"levels": [k for k, v in home["levels"].items() if v]})
    return {"home": stored}


@router.delete("", dependencies=[LiveOnly], status_code=204)
def clear_home() -> Response:
    with connection() as db:
        repository.clear_home(db)
    return Response(status_code=204)
