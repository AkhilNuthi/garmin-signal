"""Ask Signal (questions about your data) and the language-model settings behind it."""
from __future__ import annotations

import json
import queue
import threading
from collections.abc import Iterator
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from .. import config, settings_store
from ..database import connection
from ..llm import agent, feedback, ollama_provider
from ..llm.anthropic_provider import verify_key
from ..llm.base import Provider, ProviderUnavailable
from ..llm.factory import get_provider
from ..observability import logger

router = APIRouter(prefix="/api", tags=["ask"])
_busy = threading.Lock()  # one question at a time: a local model can only run one anyway

Mode = Annotated[Literal["demo", "live"], Query()]
OFF_DETAIL = "AI features are switched off. Turn them on in Settings → AI assistants."


Scalar = str | int | float | bool | None


class HistorySource(BaseModel):
    """A lookup an earlier answer made, so follow-ups ("and the week before?") can repeat it with new dates."""
    tool: str = Field(max_length=60)
    args: dict[str, Scalar] = Field(default_factory=dict)

    @field_validator("args")
    @classmethod
    def _small(cls, args: dict[str, Scalar]) -> dict[str, Scalar]:
        if len(args) > 10 or any(len(k) > 40 or (isinstance(v, str) and len(v) > 80) for k, v in args.items()):
            raise ValueError("too many or too long arguments")
        return args


class HistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=2000)
    sources: list[HistorySource] = Field(default_factory=list, max_length=8)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    history: list[HistoryItem] = Field(default_factory=list, max_length=12)  # 6 questions and answers; the agent uses the last 8


class FeedbackRequest(BaseModel):
    answer_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    rating: Literal["up", "down"]
    comment: str | None = Field(default=None, max_length=500)


class KeyRequest(BaseModel):
    key: str = Field(min_length=20, max_length=300)


def _provider() -> Provider:
    try:
        provider = get_provider()
    except ProviderUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if provider is None:
        raise HTTPException(status_code=503, detail=OFF_DETAIL)
    if config.demo_only() and provider.name == "anthropic":  # a public demo must not spend someone's Claude credit
        raise HTTPException(status_code=503, detail="This demo answers with a local model only.")
    return provider


def _acquire() -> None:
    if not _busy.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="Still answering the previous question.")


def _ask(payload: AskRequest, mode: str) -> dict[str, Any]:
    _acquire()
    try:
        return agent.ask(payload.question.strip(), mode, _provider(), [h.model_dump() for h in payload.history])
    except ProviderUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    finally:
        _busy.release()


def _sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


def _stream(payload: AskRequest, mode: str) -> Iterator[str]:
    """Run the agent on a worker thread and relay its events as Server-Sent Events. The lock is already held."""
    events: queue.Queue[dict[str, Any] | None] = queue.Queue()

    def work() -> None:
        try:
            provider = get_provider()
            result = agent.ask(payload.question.strip(), mode, provider, [h.model_dump() for h in payload.history], events.put)
            events.put({"type": "done", "result": result})
        except ProviderUnavailable as exc:
            events.put({"type": "error", "detail": str(exc)})
        except Exception as exc:  # the stream has started, so report errors as an event rather than a status code
            logger.warning("ask stream failed", extra={"error_type": type(exc).__name__})
            events.put({"type": "error", "detail": "Something went wrong while answering. Try again."})
        finally:
            _busy.release()
            events.put(None)

    threading.Thread(target=work, daemon=True).start()
    while (event := events.get()) is not None:
        yield _sse(event)


@router.post("/ask")
async def ask(payload: AskRequest, mode: Mode = "demo") -> dict[str, Any]:
    return await run_in_threadpool(_ask, payload, "demo" if config.demo_only() else mode)


@router.post("/ask/stream")
def ask_stream(payload: AskRequest, mode: Mode = "demo") -> StreamingResponse:
    """Like POST /ask, but streams progress: tool lookups, the answer as it's written, then the full result."""
    _acquire()
    try:
        _provider()  # fail fast with a status code (off, no key, demo-only) before the stream starts
    except HTTPException:
        _busy.release()
        raise
    return StreamingResponse(_stream(payload, "demo" if config.demo_only() else mode), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/ask/feedback")
def ask_feedback(payload: FeedbackRequest) -> dict[str, Any]:
    """Thumbs up / down on one answer, stored with its question and answer (looked up server-side by answer_id).
    Like every other write, it needs the app password when one is set, and SIGNAL_DEMO_ONLY refuses it."""
    try:
        entry = feedback.record(payload.answer_id, payload.rating, payload.comment)
    except OSError as exc:
        logger.warning("could not write ask feedback", extra={"error_type": type(exc).__name__})
        raise HTTPException(status_code=500, detail="Couldn't save the feedback.") from exc
    if entry is None:
        raise HTTPException(status_code=404, detail="That answer is too old to rate. Ask again and rate the new answer.")
    return {"saved": True, "answer_id": payload.answer_id, "rating": payload.rating}


@router.get("/llm/status")
def status() -> dict[str, Any]:
    name = settings_store.llm_provider()
    out: dict[str, Any] = {"provider": name, "model": settings_store.llm_model(name) if name != "off" else None,
                           "feedback": not config.demo_only(),  # a read-only public demo doesn't collect ratings
                           "anthropic_key_source": settings_store.anthropic_key_source(), "ollama_url": settings_store.ollama_url()}
    try:
        provider = get_provider()
    except ProviderUnavailable as exc:
        return {**out, "reachable": False, "error": str(exc), "privacy": "sent_to_anthropic"}
    if provider is None:
        return {**out, "reachable": False, "error": OFF_DETAIL, "privacy": None}
    return {**out, **provider.status(), "privacy": provider.privacy}


@router.post("/llm/unload")
def unload() -> dict[str, Any]:
    """Free the local model's GPU memory now; the next question loads it again (a few seconds)."""
    if settings_store.llm_provider() != "ollama":
        raise HTTPException(status_code=409, detail="Only a local model can be unloaded.")
    if not ollama_provider.unload(settings_store.ollama_url(), settings_store.llm_model("ollama")):
        raise HTTPException(status_code=503, detail=f"Ollama isn't running at {settings_store.ollama_url()}.")
    return status()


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
