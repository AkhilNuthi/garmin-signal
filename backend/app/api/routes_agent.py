"""Settings for AI assistants: the MCP agent token."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request

from .. import settings_store
from .deps import LiveOnly

router = APIRouter(prefix="/api/agent", tags=["agent"], dependencies=[LiveOnly])


def _payload(request: Request, token: str) -> dict[str, Any]:
    base = str(request.base_url).rstrip("/")
    return {"token": token, "mcp_url": f"{base}/mcp/", "demo_mcp_url": f"{base}/mcp-demo/"}


@router.get("/token")
def token(request: Request) -> dict[str, Any]:
    return _payload(request, settings_store.agent_token())


@router.post("/token/rotate")
def rotate(request: Request) -> dict[str, Any]:
    return _payload(request, settings_store.rotate_agent_token())
