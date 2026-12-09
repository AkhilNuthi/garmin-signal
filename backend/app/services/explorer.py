"""Explorer: the map tiles your GPS tracks have covered, and the geometry the map draws.

``build`` always replays every track in date order: tracks are fetched newest first, so an
incremental update would credit a tile's first visit to the wrong activity.
"""
from __future__ import annotations

import math
import sqlite3
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from . import tiles as T
from . import tracks as trk
from .common import iso, parse, week_start
from .geo import haversine_m
from .methods import method

EXPLORER_VERSION = 1
MILESTONES = (100, 250, 500, 1000, 2500, 5000, 10_000, 25_000)
PACE_DAYS = 56
MAX_ETA_DAYS = 3650  # beyond ten years the pace says nothing useful
HEATMAP_TOLERANCE_M = 10.0
PREVIEW_TOLERANCE_M = 25.0
PREVIEW_MAX_POINTS = 150
NEAREST_TARGETS = 5
COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
MAX_TARGET_RING = 50  # tiles; beyond ~100 km "nearest new tile" stops being a useful suggestion

Point = tuple[float, float]


# --- build ------------------------------------------------------------------------------------

def _decoded(track: dict[str, Any]) -> list[list[Point]]:
    return [trk.decode(s) for s in track.get("segments") or []]


def build(tracks: list[dict[str, Any]], z: int = T.ZOOM) -> dict[str, Any]:
    """Tiles with first/last visit, and per-activity explorer stats, from ``ok`` tracks."""
    ordered = sorted(tracks, key=lambda t: (t["start_date"], t.get("start_time_local") or "", str(t["activity_id"])))
    visited: dict[T.Tile, dict[str, Any]] = {}
    activities = []
    for track in ordered:
        touched = T.track_tiles(_decoded(track), z)
        new = 0
        for tile in touched:
            row = visited.get(tile)
            if row is None:
                visited[tile] = {"first_activity_id": str(track["activity_id"]), "first_date": track["start_date"],
                                 "last_date": track["start_date"], "visit_count": 1}
                new += 1
            else:
                row["last_date"] = track["start_date"]
                row["visit_count"] += 1
        keys = set(visited)
        activities.append({
            "activity_id": str(track["activity_id"]), "start_date": track["start_date"], "tiles_visited": len(touched),
            "new_tiles": new, "total_after": len(visited), "max_square_after": T.max_square(keys)["size"],
            "cluster_after": len(T.cluster(keys)),
        })
    return {"zoom": z, "tiles": visited, "activities": activities}


def rebuild(db: sqlite3.Connection) -> dict[str, int]:
    from .. import repository

    state = build(repository.list_tracks(db))
    repository.replace_explorer(db, state)
    repository.set_preference(db, "explorer_version", EXPLORER_VERSION)
    return {"tiles": len(state["tiles"]), "activities": len(state["activities"])}


def rebuild_if_outdated(db: sqlite3.Connection) -> dict[str, int] | None:
    from .. import repository

    if (repository.get_preferences(db).get("explorer_version") or 0) >= EXPLORER_VERSION:
        return None
    return rebuild(db)


# --- views ------------------------------------------------------------------------------------

def explorer_view(state: dict[str, Any], activities: list[dict[str, Any]], *, today: date, home_lat: float | None = None) -> dict[str, Any]:
    tiles = set(state["tiles"])
    rows = state["activities"]
    square = T.max_square(tiles)
    blob = T.cluster(tiles)
    total = len(tiles)

    def new_since(days: int) -> int:
        start = iso(today - timedelta(days=days - 1))
        return sum(1 for t in state["tiles"].values() if t["first_date"] >= start)

    pace = new_since(PACE_DAYS) / PACE_DAYS
    target = next((m for m in MILESTONES if m > total), None)
    remaining = target - total if target else None
    names = {str(a["activity_id"]): a for a in activities}

    weeks: dict[str, int] = defaultdict(int)
    first_week = week_start(today) - timedelta(weeks=11)
    for t in state["tiles"].values():
        monday = week_start(parse(t["first_date"]))
        if monday >= first_week:
            weeks[iso(monday)] += 1
    weekly = [{"week_start": iso(first_week + timedelta(weeks=n)), "new_tiles": weeks.get(iso(first_week + timedelta(weeks=n)), 0)}
              for n in range(12)]

    recent = [{**{k: r[k] for k in ("activity_id", "start_date", "new_tiles", "total_after")},
               "sport": names.get(r["activity_id"], {}).get("sport"), "name": names.get(r["activity_id"], {}).get("name")}
              for r in reversed(rows) if r["new_tiles"] > 0][:6]
    gap = T.next_square_gap(tiles, square["size"] + 1)
    return {
        "zoom": state.get("zoom", T.ZOOM),
        "tile_km": round(T.tile_size_km(home_lat if home_lat is not None else _mean_lat(tiles)), 2) if tiles else None,
        "totals": {"tiles": total, "max_square": square["size"], "cluster": len(blob), "gps_activities": len(rows),
                   "new_7d": new_since(7), "new_30d": new_since(30)},
        "next_milestone": {"target": target, "remaining": remaining,
                           "eta_days": eta if (eta := round(remaining / pace) if pace > 0 else None) and eta <= MAX_ETA_DAYS else None,
                           "pace_per_week": round(pace * 7, 1)} if target else None,
        "square_gap": {k: gap[k] for k in ("size", "missing")} if gap else None,
        "weekly": weekly,
        "recent": recent,
        "methodology": method("explorer"),
    }


def _mean_lat(tiles: set[T.Tile]) -> float:
    ys = sorted(y for _, y in tiles)
    _, s, _, n = T.tile_bounds(0, ys[len(ys) // 2])
    return (s + n) / 2


def tile_in_zone(tile: T.Tile, zones: list[dict[str, Any]], z: int = T.ZOOM) -> bool:
    """Whether any privacy zone circle overlaps the tile (nearest point of the tile to the zone centre)."""
    if not zones:
        return False
    west, south, east, north = T.tile_bounds(*tile, z)
    return any(haversine_m(min(max(zone["lat"], south), north), min(max(zone["lon"], west), east), zone["lat"], zone["lon"])
               <= zone["radius_m"] for zone in zones)


def _centre(tile: T.Tile, z: int = T.ZOOM) -> Point:
    west, south, east, north = T.tile_bounds(*tile, z)
    return (south + north) / 2, (west + east) / 2


def targets(tiles: set[T.Tile], gap: dict[str, Any] | None, zones: list[dict[str, Any]], *, home: Point | None = None,
            z: int = T.ZOOM, nearest: int = NEAREST_TARGETS) -> dict[str, Any] | None:
    """Unvisited tiles worth a trip: the next-square gap, and the ``nearest`` unvisited tiles to an origin.

    The origin is home (a city centre) unless a privacy zone covers it, else the middle of the cluster (or of all
    tiles). Distances are straight lines from the origin to tile centres. Tiles touching a privacy zone are never targets.
    """
    if not tiles:
        return None
    if home and not any(haversine_m(*home, zone["lat"], zone["lon"]) <= zone["radius_m"] for zone in zones):
        origin, kind = home, "home"
    else:
        core = T.cluster(tiles) or tiles
        points = [_centre(t, z) for t in core]
        origin, kind = (sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points)), "cluster" if core is not tiles else "tiles"

    def entry(tile: T.Tile) -> dict[str, Any]:
        lat, lon = _centre(tile, z)
        heading = math.degrees(math.atan2((lon - origin[1]) * math.cos(math.radians(origin[0])), lat - origin[0])) % 360
        return {"x": tile[0], "y": tile[1], "km": round(haversine_m(*origin, lat, lon) / 1000, 1),
                "direction": COMPASS[round(heading / 45) % 8]}

    ox, oy = (int(v) for v in T.to_tile_f(*origin, z))
    found: list[tuple[float, T.Tile]] = []
    for r in range(MAX_TARGET_RING + 1):
        ring = [(ox + dx, oy + dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1) if max(abs(dx), abs(dy)) == r]
        found += [(haversine_m(*origin, *_centre(t, z)), t) for t in ring if t not in tiles and not tile_in_zone(t, zones, z)]
        found.sort()
        # Anything in a later ring is at least (r) tiles away; stop once the shortlist is closer than that.
        if len(found) >= nearest and found[nearest - 1][0] <= r * T.tile_size_km(origin[0], z) * 1000:
            break
    square = [t for t in (gap or {}).get("missing_tiles", []) if not tile_in_zone(t, zones, z)]
    return {"origin": kind, "square": [entry(t) for t in square], "nearest": [entry(t) for _, t in found[:nearest]]}


def tiles_view(state: dict[str, Any], *, today: date, zones: list[dict[str, Any]] | None = None,
               home: Point | None = None) -> dict[str, Any]:
    """Tile geometry for the map: every tile, the cluster, max square, the next-square gap and targets.

    Tiles overlapping a privacy zone are left out (``hidden`` counts them); totals elsewhere still include them.
    """
    tiles = set(state["tiles"])
    blob = T.cluster(tiles)
    square = T.max_square(tiles)
    gap = T.next_square_gap(tiles, square["size"] + 1)
    fresh = iso(today - timedelta(days=6))
    z = state.get("zoom", T.ZOOM)
    hidden = {t for t in tiles if tile_in_zone(t, zones or [], z)}
    return {
        "zoom": z,
        "tiles": [{"x": x, "y": y, "first_date": t["first_date"], "visits": t["visit_count"],
                   "cluster": (x, y) in blob, "new": t["first_date"] >= fresh}
                  for (x, y), t in sorted(state["tiles"].items()) if (x, y) not in hidden],
        "hidden": len(hidden),
        "hidden_dates": sorted(state["tiles"][t]["first_date"] for t in hidden),  # dates only, so a replay can count them
        "max_square": square if square["size"] else None,
        "gap": {"size": gap["size"], "x": gap["x"], "y": gap["y"],
                "missing": [list(t) for t in gap["missing_tiles"] if not tile_in_zone(t, zones or [], z)]} if gap else None,
        "targets": targets(tiles, gap, zones or [], home=home, z=z),
    }


def in_period(day: str, since: str | None, until: str | None) -> bool:
    return (since is None or day >= since) and (until is None or day <= until)


def period_view(tracks: list[dict[str, Any]], full: dict[str, Any], *, since: str | None, until: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Explorer state for the tracks recorded in [since, until], and its totals.

    ``tiles`` counts tiles touched in the period; ``new_tiles`` those whose first visit ever falls in it.
    """
    state = build([t for t in tracks if in_period(t["start_date"], since, until)])
    keys = set(state["tiles"])
    totals = {"since": since, "until": until, "tiles": len(keys), "max_square": T.max_square(keys)["size"],
              "cluster": len(T.cluster(keys)), "gps_activities": len(state["activities"]),
              "new_tiles": sum(1 for t in keys if t in full["tiles"] and in_period(full["tiles"][t]["first_date"], since, until))}
    return state, totals


RECORD_IDS = ("fastest_pace", "longest_run", "most_climbing")


def route_records(activities: list[dict[str, Any]], tracks: list[dict[str, Any]], *, since: str | None = None,
                  until: str | None = None) -> list[dict[str, Any]]:
    """Personal records that have a GPS route: fastest 5 km+ run pace, longest run, most climbing, and the longest
    activity of every other sport with a distance. Built on ``training.personal_records``."""
    from .training import personal_records

    tracked = {str(t["activity_id"]) for t in tracks}
    pool = [a for a in activities if str(a["activity_id"]) in tracked and in_period(a["start_date"], since, until)]
    names = {str(a["activity_id"]): a for a in pool}
    records = [r for r in personal_records(pool) if r["id"] in RECORD_IDS]
    records.sort(key=lambda r: RECORD_IDS.index(r["id"]))
    for sport in sorted({a["sport"] for a in pool} - {"Run"}):
        far = [a for a in pool if a["sport"] == sport and a.get("distance_meters")]
        if far:
            top = max(far, key=lambda a: a["distance_meters"])
            records.append({"id": f"longest_{sport.lower()}", "title": f"Longest {sport.lower()}", "value": round(top["distance_meters"] / 1000, 2),
                            "unit": "km", "date": top["start_date"], "activity_id": top["activity_id"]})
    return [{**r, "activity_id": str(r["activity_id"]), "sport": names[str(r["activity_id"])]["sport"],
             "name": names[str(r["activity_id"])].get("name")} for r in records]


# --- geometry ---------------------------------------------------------------------------------

def trim_privacy(segments: list[list[Point]], zones: list[dict[str, Any]]) -> list[list[Point]]:
    """Drop points inside any privacy zone, splitting lines there. Applied to geometry only, never to tile counts."""
    if not zones:
        return segments
    out: list[list[Point]] = []
    for segment in segments:
        current: list[Point] = []
        for lat, lon in segment:
            if any(haversine_m(lat, lon, z["lat"], z["lon"]) <= z["radius_m"] for z in zones):
                if len(current) >= 2:
                    out.append(current)
                current = []
            else:
                current.append((lat, lon))
        if len(current) >= 2:
            out.append(current)
    return out


def geometry(track: dict[str, Any], zones: list[dict[str, Any]], tolerance_m: float | None = None,
             cap: int = trk.MAX_POINTS) -> list[list[list[float]]]:
    """A track as GeoJSON-ordered [lon, lat] lines, privacy-trimmed and optionally re-simplified."""
    segments = _decoded(track)
    if tolerance_m:
        segments = trk.simplify_track(segments, tolerance_m, cap)
    return [[[lon, lat] for lat, lon in s] for s in trim_privacy(segments, zones)]


def heatmap(tracks: list[dict[str, Any]], zones: list[dict[str, Any]], *, sport: str | None = None, since: str | None = None,
            until: str | None = None) -> dict[str, Any]:
    lines = []
    for t in tracks:
        if (sport and t["sport"] != sport) or not in_period(t["start_date"], since, until):
            continue
        for coords in geometry(t, zones, HEATMAP_TOLERANCE_M):
            lines.append({"activity_id": str(t["activity_id"]), "sport": t["sport"], "date": t["start_date"], "coords": coords})
    return {"count": len({line["activity_id"] for line in lines}), "lines": lines}


def route_cards(tracks: list[dict[str, Any]], rows: list[dict[str, Any]], zones: list[dict[str, Any]],
                ids: set[str] | None = None) -> dict[str, dict[str, Any]]:
    """Per-activity card extras: whether a track exists, new tiles, and a small route preview."""
    stats = {r["activity_id"]: r for r in rows}
    out = {}
    for t in tracks:
        aid = str(t["activity_id"])
        if ids is not None and aid not in ids:
            continue
        out[aid] = {"has_track": True, "new_tiles": stats.get(aid, {}).get("new_tiles"),
                    "route_preview": geometry(t, zones, PREVIEW_TOLERANCE_M, PREVIEW_MAX_POINTS)}
    return out


def latest_new_ground(rows: list[dict[str, Any]], activities: list[dict[str, Any]], *, today: date, days: int = 7) -> dict[str, Any] | None:
    """The newest activity in the last ``days`` that unlocked tiles (for a Today toast)."""
    start = iso(today - timedelta(days=days - 1))
    hit = next((r for r in reversed(rows) if r["new_tiles"] > 0 and r["start_date"] >= start), None)
    if not hit:
        return None
    name = next((a.get("name") for a in activities if str(a["activity_id"]) == hit["activity_id"]), None)
    return {"activity_id": hit["activity_id"], "date": hit["start_date"], "new_tiles": hit["new_tiles"], "name": name}
