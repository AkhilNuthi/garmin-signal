"""GPS track cleaning, simplification and polyline encoding (pure functions).

Input is Garmin's activity *details* payload (``geoPolylineDTO.polyline``). Output is a compact
track: a list of segments, each a Google-encoded polyline (1e-5 degrees, about 1 m).
"""
from __future__ import annotations

import math
from typing import Any

from .geo import haversine_m

MAX_SPEED_MS = 60.0       # faster than this between fixes is a GPS spike, not movement
GAP_SPLIT_M = 1000.0      # a jump this long (at plausible speed) starts a new segment
SPIKE_RESET = 5           # after this many consecutive spikes, trust the new position
TOLERANCE_M = 5.0         # Douglas–Peucker tolerance
MAX_POINTS = 4000
MAX_LAT = 85.05           # Web Mercator limit
EARTH_R = 6_371_008.8

Point = tuple[float, float]


def parse_details(payload: Any) -> list[dict[str, Any]]:
    """Raw polyline points from a details payload; [] when the activity has no GPS."""
    if not isinstance(payload, dict):
        return []
    points = (payload.get("geoPolylineDTO") or {}).get("polyline") or []
    return [p for p in points if isinstance(p, dict)]


def _usable(p: dict[str, Any]) -> bool:
    lat, lon = p.get("lat"), p.get("lon")
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)) or p.get("valid") is False:
        return False
    return not (lat == 0 and lon == 0) and abs(lat) <= MAX_LAT and abs(lon) <= 180


def clean(points: list[dict[str, Any]]) -> list[list[Point]]:
    """Drop invalid fixes and speed spikes; split into segments at long gaps. Segments have ≥2 points."""
    segments: list[list[Point]] = []
    current: list[Point] = []
    prev: dict[str, Any] | None = None
    spikes = 0
    for p in filter(_usable, points):
        if prev is not None:
            d = haversine_m(prev["lat"], prev["lon"], p["lat"], p["lon"])
            dt = _seconds(prev, p)
            if dt is not None and dt > 0 and d / dt > MAX_SPEED_MS and spikes < SPIKE_RESET:
                spikes += 1
                continue
            if d > GAP_SPLIT_M or spikes >= SPIKE_RESET:
                segments.append(current)
                current = []
        current.append((float(p["lat"]), float(p["lon"])))
        prev, spikes = p, 0
    segments.append(current)
    return [s for s in segments if len(s) >= 2]


def _seconds(a: dict[str, Any], b: dict[str, Any]) -> float | None:
    ta, tb = a.get("time"), b.get("time")
    if isinstance(ta, (int, float)) and isinstance(tb, (int, float)):
        return (tb - ta) / 1000.0  # Garmin times are epoch milliseconds
    return None


def simplify(points: list[Point], tolerance_m: float = TOLERANCE_M) -> list[Point]:
    """Iterative Douglas–Peucker in a local equirectangular metre projection."""
    if len(points) < 3:
        return list(points)
    lat0 = math.radians(points[0][0])
    xy = [(math.radians(lon) * math.cos(lat0) * EARTH_R, math.radians(lat) * EARTH_R) for lat, lon in points]
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        index, worst = 0, tolerance_m
        for i in range(first + 1, last):
            d = _segment_distance(xy[i], xy[first], xy[last])
            if d > worst:
                index, worst = i, d
        if index:
            keep[index] = True
            stack += [(first, index), (index, last)]
    return [p for p, k in zip(points, keep, strict=True) if k]


def _segment_distance(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def simplify_track(segments: list[list[Point]], tolerance_m: float = TOLERANCE_M, cap: int = MAX_POINTS) -> list[list[Point]]:
    """Simplify every segment, doubling the tolerance until the whole track fits in ``cap`` points."""
    while True:
        out = [simplify(s, tolerance_m) for s in segments]
        if sum(map(len, out)) <= cap:
            return out
        tolerance_m *= 2


def encode(points: list[Point]) -> str:
    """Google encoded polyline algorithm, precision 5."""
    out: list[str] = []
    prev_lat = prev_lon = 0
    for lat, lon in points:
        ilat, ilon = round(lat * 1e5), round(lon * 1e5)
        for delta in (ilat - prev_lat, ilon - prev_lon):
            value = ~(delta << 1) if delta < 0 else delta << 1
            while value >= 0x20:
                out.append(chr((0x20 | (value & 0x1F)) + 63))
                value >>= 5
            out.append(chr(value + 63))
        prev_lat, prev_lon = ilat, ilon
    return "".join(out)


def decode(text: str) -> list[Point]:
    points: list[Point] = []
    index = lat = lon = 0
    while index < len(text):
        deltas = []
        for _ in range(2):
            shift = result = 0
            while True:
                byte = ord(text[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lon += deltas[1]
        points.append((lat / 1e5, lon / 1e5))
    return points


def build_track(payload: Any) -> dict[str, Any]:
    """Everything stored in ``activity_tracks`` for one details payload (status ``ok`` or ``no_gps``)."""
    raw = parse_details(payload)
    segments = simplify_track(clean(raw))
    if not segments:
        return {"status": "no_gps", "points_raw": len(raw), "points_kept": 0, "segments": []}
    flat = [p for s in segments for p in s]
    lats, lons = [p[0] for p in flat], [p[1] for p in flat]
    return {
        "status": "ok", "points_raw": len(raw), "points_kept": len(flat),
        "segments": [encode(s) for s in segments],
        "bbox": (min(lats), min(lons), max(lats), max(lons)),
    }
