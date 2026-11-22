"""Ask Signal (questions about your data) and the language-model settings behind it."""
from __future__ import annotations

import threading
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from .. import config, settings_store
from ..database import connection
from ..llm import agent
from ..llm.anthropic_provider import verify_key
from ..llm.base import ProviderUnavailable
from ..llm.factory import get_provider

router = APIRouter(prefix="/api", tags=["ask"])
_busy = threading.Lock()  # one question at a time: a local model can only run one anyway

Mode = Annotated[Literal["demo", "live"], Query()]
OFF_DETAIL = "AI features are switched off. Turn them on in Settings → AI assistants."


class HistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=2000)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    history: list[HistoryItem] = Field(default_factory=list, max_length=6)


class KeyRequest(BaseModel):
    key: str = Field(min_length=20, max_length=300)


def _ask(payload: AskRequest, mode: str) -> dict[str, Any]:
    if not _busy.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Still answering the previous question.")
    try:
        provider = get_provider()
        if provider is None:
            raise HTTPException(status_code=503, detail=OFF_DETAIL)
        if config.demo_only() and provider.name == "anthropic":  # a public demo must not spend someone's Claude credit
            raise HTTPException(status_code=503, detail="This demo answers with a local model only.")
        return agent.ask(payload.question.strip(), mode, provider, [h.model_dump() for h in payload.history])
    except ProviderUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    finally:
        _busy.release()


@router.post("/ask")
async def ask(payload: AskRequest, mode: Mode = "demo") -> dict[str, Any]:
    return await run_in_threadpool(_ask, payload, "demo" if config.demo_only() else mode)


@router.get("/llm/status")
def status() -> dict[str, Any]:
    name = settings_store.llm_provider()
    out: dict[str, Any] = {"provider": name, "model": settings_store.llm_model(name) if name != "off" else None,
                           "anthropic_key_source": settings_store.anthropic_key_source(), "ollama_url": settings_store.ollama_url()}
    try:
        provider = get_provider()
    except ProviderUnavailable as exc:
        return {**out, "reachable": False, "error": str(exc), "privacy": "sent_to_anthropic"}
    if provider is None:
        return {**out, "reachable": False, "error": OFF_DETAIL, "privacy": None}
    return {**out, **provider.status(), "privacy": provider.privacy}


@router.put("/llm/anthropic-key")
def save_key(payload: KeyRequest) -> dict[str, Any]:
    try:
        verify_key(payload.key.strip())
    except ProviderUnavailable as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    with connection() as db:
        settings_store.save_anthropic_api_key(db, payload.key)
    return status()


@router.delete("/llm/anthropic-key", status_code=204)
def delete_key() -> Response:
    with connection() as db:
        settings_store.clear_anthropic_api_key(db)
    return Response(status_code=204)
