from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Response

from .. import clock, repository
from ..database import connection
from ..services import explorer
from ..services.recovery import BASELINE_DAYS
from ..services.training import activity_summary, load_model
from .deps import LiveOnly, Source
from .schemas import NoteRequest, ResultRequest

router = APIRouter(prefix="/api", tags=["activities"])


@router.get("/activities")
def activities(
    source: Source,
    days: Annotated[int, Query(ge=1, le=3650)] = 90,
    sport: str | None = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    everything = source.activities()
    cutoff = (clock.today() - timedelta(days=days - 1)).isoformat()
    selected = [a for a in everything if a["start_date"] >= cutoff]
    if sport:
        selected = [a for a in selected if a["sport"].lower() == sport.lower()]
    if q and (needle := q.strip().lower()):
        selected = [a for a in selected if needle in f"{a['name']} {a['sport']} {a.get('location_name') or ''}".lower()]
    selected.sort(key=lambda a: (a["start_date"], a.get("start_time_local") or ""), reverse=True)
    since = (clock.today() - timedelta(days=BASELINE_DAYS)).isoformat()
    model, notes = load_model(everything, source.daily(since)), source.notes()
    page = selected[offset: offset + limit]
    routes = explorer.route_cards(source.tracks(), source.explorer()["activities"], source.privacy_zones(),
                                  {str(a["activity_id"]) for a in page})
    return {
        "total": len(selected),
        "sports": sorted({a["sport"] for a in everything}),
        "items": [activity_summary(a, model, notes, routes.get(str(a["activity_id"]))) for a in page],
    }


@router.put("/activities/{activity_id}/note", dependencies=[LiveOnly])
def save_note(activity_id: str, payload: NoteRequest) -> dict[str, Any]:
    with connection() as db:
        if not repository.activity_exists(db, activity_id):
            raise HTTPException(status_code=404, detail="Activity not found.")
        repository.save_note(db, activity_id, payload.rpe, payload.note.strip())
    return {"activity_id": activity_id, "rpe": payload.rpe, "note": payload.note.strip()}


@router.get("/results")
def results(source: Source) -> list[dict[str, Any]]:
    return source.results()


@router.post("/results", dependencies=[LiveOnly])
def add_result(payload: ResultRequest) -> dict[str, Any]:
    with connection() as db:
        result_id = repository.add_result(db, payload.event_date.isoformat(), payload.distance_meters, payload.time_seconds, payload.label)
    return {"result_id": result_id, **payload.model_dump(mode="json")}


@router.delete("/results/{result_id}", status_code=204, dependencies=[LiveOnly])
def delete_result(result_id: int) -> Response:
    with connection() as db:
        if not repository.delete_result(db, result_id):
            raise HTTPException(status_code=404, detail="Result not found.")
    return Response(status_code=204)
