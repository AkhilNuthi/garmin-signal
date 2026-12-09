"""Explorer: covered map tiles, route heatmap, single tracks and privacy zones.

Session-guarded ``/api/*`` routes only: GPS geometry and tile ids are never reachable with the ML token.
"""
from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

from .. import clock, repository
from ..database import connection
from ..services import explorer
from .deps import LiveOnly, Source

router = APIRouter(prefix="/api", tags=["explorer"])


class PrivacyZoneRequest(BaseModel):
    lat: float = Field(ge=-85.05, le=85.05)
    lon: float = Field(ge=-180, le=180)
    radius_m: int = Field(ge=100, le=5000)
    label: str | None = Field(default=None, max_length=40)


@router.get("/explorer")
def explorer_summary(source: Source) -> dict[str, Any]:
    home = source.home()
    return explorer.explorer_view(source.explorer(), source.activities(), today=clock.today(),
                                  home_lat=home.get("lat") if home else None)


def _iso(day: date | None) -> str | None:
    return day.isoformat() if day else None


@router.get("/explorer/tiles")
def explorer_tiles(source: Source, since: date | None = None, until: date | None = None) -> dict[str, Any]:
    """All tiles, or with ``since``/``until`` only those touched by tracks in the period, plus its totals."""
    if since or until:
        state, period = explorer.period_view(source.tracks(), source.explorer(), since=_iso(since), until=_iso(until))
        view = explorer.tiles_view(state, today=clock.today(), zones=source.privacy_zones())
        return {**view, "gap": None, "targets": None, "period": period}  # targets are about all-time progress
    home = source.home()
    return {**explorer.tiles_view(source.explorer(), today=clock.today(), zones=source.privacy_zones(),
                                  home=(home["lat"], home["lon"]) if home and home.get("lat") is not None else None),
            "period": None}


@router.get("/explorer/heatmap")
def explorer_heatmap(source: Source, sport: Annotated[str | None, Query(max_length=30)] = None,
                     since: date | None = None, until: date | None = None) -> dict[str, Any]:
    return explorer.heatmap(source.tracks(), source.privacy_zones(), sport=sport, since=_iso(since), until=_iso(until))


@router.get("/explorer/records")
def explorer_records(source: Source, since: date | None = None, until: date | None = None) -> list[dict[str, Any]]:
    return explorer.route_records(source.activities(), source.tracks(), since=_iso(since), until=_iso(until))


@router.get("/activities/{activity_id}/track")
def activity_track(activity_id: str, source: Source) -> dict[str, Any]:
    track = next((t for t in source.tracks() if str(t["activity_id"]) == activity_id), None)
    if track is None:
        raise HTTPException(status_code=404, detail="No GPS track for this activity.")
    row = next((r for r in source.explorer()["activities"] if r["activity_id"] == activity_id), {})
    return {"activity_id": activity_id, "sport": track["sport"], "date": track["start_date"],
            "lines": explorer.geometry(track, source.privacy_zones()),
            "tiles_visited": row.get("tiles_visited"), "new_tiles": row.get("new_tiles")}


@router.get("/explorer/privacy-zones")
def privacy_zones(source: Source) -> list[dict[str, Any]]:
    return source.privacy_zones()


@router.post("/explorer/privacy-zones", status_code=201, dependencies=[LiveOnly])
def add_privacy_zone(payload: PrivacyZoneRequest) -> dict[str, Any]:
    with connection() as db:
        zone_id = repository.add_privacy_zone(db, payload.lat, payload.lon, payload.radius_m, payload.label)
    return {"zone_id": zone_id, **payload.model_dump()}


@router.delete("/explorer/privacy-zones/{zone_id}", status_code=204, dependencies=[LiveOnly])
def delete_privacy_zone(zone_id: int) -> Response:
    with connection() as db:
        if not repository.delete_privacy_zone(db, zone_id):
            raise HTTPException(status_code=404, detail="Privacy zone not found.")
    return Response(status_code=204)
