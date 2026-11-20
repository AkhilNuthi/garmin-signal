"""Is a newer Signal available? Respects the ``check_updates`` preference and SIGNAL_UPDATE_CHECK."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from .. import settings_store
from ..services import updates

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/updates")
def check_for_updates() -> dict[str, Any]:
    return updates.check(enabled=settings_store.check_updates())
