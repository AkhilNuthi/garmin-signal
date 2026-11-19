"""Home location for the Expedition: geodesy, a one-time boundary lookup and nearby-city landmarks.

The only network call is ``lookup()``. It sends the typed place name to OpenStreetMap
Nominatim three times (city, state, country), once each, at most one request per
second, under a generic User-Agent, as the Nominatim usage policy asks. The result
is stored locally and nothing else ever leaves the machine.

Perimeters depend on map resolution (the coastline paradox), so each level is
measured at a fixed, documented Nominatim simplification threshold. See
docs/methodology/expedition.md.
"""
from __future__ import annotations

import json
import math
import time
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

import requests

EARTH_RADIUS_M = 6_371_008.8  # IUGG mean Earth radius
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "GarminSignal (self-hosted personal dashboard)"
REQUEST_GAP_S = 1.1
# Nominatim polygon_threshold (degrees) used to *measure* each perimeter: about 50 m, 100 m and 500 m.
MEASURE_THRESHOLD = {"city": 0.0005, "state": 0.001, "country": 0.005}
# Douglas–Peucker tolerance (degrees) for the outlines drawn on the globe.
DISPLAY_TOLERANCE = {"city": 0.002, "state": 0.01, "country": 0.03}
PLACES_FILE = Path(__file__).resolve().parents[1] / "geodata" / "places.json"
CITIES_FILE = Path(__file__).resolve().parents[1] / "geodata" / "cities.json"
LANDMARK_MIN_M = 40_000
LANDMARK_STEP = 1.3
HOME_RADIUS_M = 30_000
NEARBY_M = 400_000
NEARBY_MAX_SCALERANK = 4
LANDMARK_MAX_SCALERANK = 3


class GeoLookupError(Exception):
    """The place could not be resolved; ``status`` is the HTTP status to report."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


# --- geodesy ------------------------------------------------------------------------------------

def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def ring_length_m(ring: list[list[float]]) -> float:
    """Length of a [lon, lat] ring along great circles."""
    return sum(haversine_m(a[1], a[0], b[1], b[0]) for a, b in zip(ring, ring[1:], strict=False))


def _polygons(geometry: dict[str, Any] | None) -> list[list[list[list[float]]]]:
    if not geometry:
        return []
    if geometry["type"] == "Polygon":
        return [geometry["coordinates"]]
    if geometry["type"] == "MultiPolygon":
        return geometry["coordinates"]
    return []


def perimeter_m(geometry: dict[str, Any] | None) -> float | None:
    """Sum of exterior-ring lengths (islands included, holes excluded); None for non-areal geometry."""
    polygons = _polygons(geometry)
    return sum(ring_length_m(p[0]) for p in polygons) if polygons else None


def destination(lat: float, lon: float, bearing_deg: float, distance_m: float) -> tuple[float, float]:
    """Point reached travelling ``distance_m`` along a great circle from (lat, lon) at an initial bearing."""
    d = distance_m / EARTH_RADIUS_M
    p1, l1, b = math.radians(lat), math.radians(lon), math.radians(bearing_deg)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), (math.degrees(l2) + 540) % 360 - 180


def _perpendicular(p: list[float], a: list[float], b: list[float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == dy == 0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    return abs(dy * p[0] - dx * p[1] + b[0] * a[1] - b[1] * a[0]) / math.hypot(dx, dy)


def _rdp(points: list[list[float]], tolerance: float) -> list[list[float]]:
    """Iterative Ramer–Douglas–Peucker on planar lon/lat (fine for display-only outlines)."""
    if len(points) < 3:
        return points
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        start, end = stack.pop()
        best, index = 0.0, None
        for i in range(start + 1, end):
            dist = _perpendicular(points[i], points[start], points[end])
            if dist > best:
                best, index = dist, i
        if index is not None and best > tolerance:
            keep[index] = True
            stack += [(start, index), (index, end)]
    return [p for p, k in zip(points, keep, strict=True) if k]


def simplify(geometry: dict[str, Any] | None, tolerance: float) -> dict[str, Any] | None:
    """Simplified MultiPolygon of exterior rings only; rings that collapse below a triangle are dropped."""
    rings = []
    for polygon in _polygons(geometry):
        ring = _rdp(polygon[0], tolerance)
        if len(ring) >= 4:
            rings.append([[[round(x, 4), round(y, 4)] for x, y in ring]])
    return {"type": "MultiPolygon", "coordinates": rings} if rings else None


# --- one-time lookup ----------------------------------------------------------------------------

Getter = Callable[..., Any]


def _search(params: dict[str, Any], level: str, get: Getter, sleep: Callable[[float], None]) -> dict[str, Any] | None:
    query = {"format": "jsonv2", "polygon_geojson": 1, "addressdetails": 1, "limit": 1,
             "polygon_threshold": MEASURE_THRESHOLD[level], **params}
    try:
        response = get(NOMINATIM_URL, params=query, headers={"User-Agent": USER_AGENT}, timeout=30)
        response.raise_for_status()
        results = response.json()
    except requests.RequestException as exc:
        raise GeoLookupError(f"OpenStreetMap lookup failed: {exc}") from exc
    finally:
        sleep(REQUEST_GAP_S)
    return results[0] if results else None


def _level(result: dict[str, Any] | None, level: str, name: str | None) -> dict[str, Any] | None:
    if not result:
        return None
    geometry = result.get("geojson")
    perimeter = perimeter_m(geometry)
    return {"name": name or result.get("name"), "osm_id": f"{result.get('osm_type')}/{result.get('osm_id')}",
            "perimeter_m": round(perimeter) if perimeter else None,
            "outline": simplify(geometry, DISPLAY_TOLERANCE[level])}


def lookup(query: str, *, get: Getter = requests.get, sleep: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    """Resolve a typed place to home coordinates plus city, state and country boundaries."""
    city = _search({"q": query}, "city", get, sleep)
    if not city:
        raise GeoLookupError(f"OpenStreetMap has no place called “{query}”.", status=404)
    address = city.get("address", {})
    city_name = next((address[k] for k in ("city", "town", "village", "municipality", "county") if address.get(k)), city.get("name"))
    state_name, country_name = address.get("state"), address.get("country")
    state = _search({"state": state_name, "country": country_name}, "state", get, sleep) if state_name and country_name else None
    country = _search({"country": country_name}, "country", get, sleep) if country_name else None
    return {
        "query": query,
        "name": city_name,
        "display_name": city.get("display_name"),
        "lat": round(float(city["lat"]), 5),
        "lon": round(float(city["lon"]), 5),
        "country_code": (address.get("country_code") or "").upper() or None,
        "levels": {
            "city": _level(city, "city", city_name),
            "state": _level(state, "state", state_name),
            "country": _level(country, "country", country_name),
        },
        "source": "OpenStreetMap Nominatim (© OpenStreetMap contributors, ODbL)",
        "measure_threshold_deg": MEASURE_THRESHOLD,
        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def summary(home: dict[str, Any] | None) -> dict[str, Any] | None:
    """The home record without outlines (what the journey view needs)."""
    if not home:
        return None
    return {**{k: v for k, v in home.items() if k != "levels"},
            "levels": {k: ({kk: vv for kk, vv in v.items() if kk != "outline"} if v else None) for k, v in home["levels"].items()}}


# --- nearby-city landmarks ----------------------------------------------------------------------

@cache
def places() -> list[tuple[str, str, float, float, int, int]]:
    """(name, country, lat, lon, population, scalerank) from Natural Earth; scalerank 0 is the most prominent."""
    payload = json.loads(PLACES_FILE.read_text(encoding="utf-8"))
    return [tuple(row) for row in payload["rows"]]


def _notable(distance_m: float, scalerank: int) -> bool:
    """Far away, only well-known cities qualify; close to home, regional centres do too."""
    return scalerank <= (NEARBY_MAX_SCALERANK if distance_m <= NEARBY_M else LANDMARK_MAX_SCALERANK)


def city_ladder(lat: float, lon: float, home_name: str) -> list[dict[str, Any]]:
    """Great-circle distances from home to notable real cities, at most one per distance band
    (bands grow ×1.3). Within a band the most prominent city on the map wins (Natural Earth
    scalerank), then the most populous."""
    candidates = []
    for name, country, plat, plon, population, scalerank in places():
        distance = haversine_m(lat, lon, plat, plon)
        if distance >= max(HOME_RADIUS_M, LANDMARK_MIN_M) and name != home_name and _notable(distance, scalerank):
            candidates.append((distance, scalerank, population, name, country))
    candidates.sort()
    ladder: list[dict[str, Any]] = []
    upper = LANDMARK_MIN_M * LANDMARK_STEP
    band: list[tuple[float, int, int, str, str]] = []
    for item in candidates + [(math.inf, 0, 0, "", "")]:
        while item[0] >= upper:
            if band:
                distance, _, _, name, country = min(band, key=lambda c: (c[1], -c[2]))
                ladder.append({"name": f"{home_name} → {name}", "place": name, "country": country,
                               "distance_m": round(distance), "approx": False, "kind": "great_circle"})
                band = []
            if item[0] == math.inf:
                return ladder
            upper *= LANDMARK_STEP
        band.append(item)
    return ladder


# --- home-city suggestions ----------------------------------------------------------------------

def _fold(text: str) -> str:
    """Case- and accent-insensitive form for matching ("São Paulo" ~ "sao paulo")."""
    return "".join(ch for ch in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(ch))


@cache
def cities() -> list[tuple[str, str, str, int, str]]:
    """(name, state, country, population, folded name) from GeoNames, most populous first."""
    payload = json.loads(CITIES_FILE.read_text(encoding="utf-8"))
    return [(n, s, c, p, _fold(n)) for n, s, c, p in payload["rows"]]


def suggest(query: str, limit: int = 8) -> list[dict[str, Any]]:
    """Cities whose name starts with the query (then contains it), most populous first."""
    needle = _fold(" ".join(query.split()))
    if len(needle) < 2:
        return []
    prefix, inside = [], []
    for name, state, country, population, folded in cities():
        if folded.startswith(needle):
            prefix.append((name, state, country, population))
        elif needle in folded and len(inside) < limit:
            inside.append((name, state, country, population))
        if len(prefix) >= limit:
            break
    return [{"label": ", ".join(part for part in (name, state, country) if part), "name": name, "state": state,
             "country": country, "population": population} for name, state, country, population in (prefix + inside)[:limit]]
