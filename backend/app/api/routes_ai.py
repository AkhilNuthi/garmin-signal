"""How Ask Signal is doing: speed, grounding, repairs and feedback from its local logs."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from fastapi.concurrency import run_in_threadpool

from .. import config
from ..services import ai_health

router = APIRouter(prefix="/api/ai", tags=["ai"])


@router.get("/health")
async def health(days: int = Query(default=7, ge=1, le=90), recent: int = Query(default=5, ge=0, le=20)) -> dict[str, Any]:
    """In demo-only mode (a public showcase) the questions behind thumbs-down ratings are left out: visitors wrote them."""
    return await run_in_threadpool(ai_health.health, days, recent, not config.demo_only())
