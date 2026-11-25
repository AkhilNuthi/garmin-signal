"""Slippy-map tile maths for Explorer (pure functions).

Tiles are Web Mercator tiles at zoom 14 (about 2.4 km across at the equator, 1.5 km at 50°).
"""
from __future__ import annotations

import math
from bisect import bisect_left
from collections import deque
from collections.abc import Iterable, Iterator

ZOOM = 14

Tile = tuple[int, int]


def to_tile_f(lat: float, lon: float, z: int = ZOOM) -> tuple[float, float]:
    """Fractional tile coordinates (x grows east, y grows south)."""
    n = 2 ** z
    lat_r = math.radians(max(-85.05112878, min(85.05112878, lat)))
    return (lon + 180.0) / 360.0 * n, (1.0 - math.asinh(math.tan(lat_r)) / math.pi) / 2.0 * n


def tile_bounds(x: int, y: int, z: int = ZOOM) -> tuple[float, float, float, float]:
    """(west, south, east, north) in degrees."""
    n = 2 ** z

    def lat(yy: float) -> float:
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * yy / n))))
    return x / n * 360.0 - 180.0, lat(y + 1), (x + 1) / n * 360.0 - 180.0, lat(y)


def tile_size_km(lat: float, z: int = ZOOM) -> float:
    return 40_075.016686 * math.cos(math.radians(lat)) / 2 ** z


def segment_tiles(a: tuple[float, float], b: tuple[float, float]) -> Iterator[Tile]:
    """Every tile the straight segment a→b (fractional tile coords) touches (Amanatides–Woo, supercover at corners)."""
    (x0, y0), (x1, y1) = a, b
    cx, cy = math.floor(x0), math.floor(y0)
    ex, ey = math.floor(x1), math.floor(y1)
    yield cx, cy
    dx, dy = x1 - x0, y1 - y0
    step_x, step_y = (1 if dx > 0 else -1), (1 if dy > 0 else -1)
    t_dx = abs(1 / dx) if dx else math.inf
    t_dy = abs(1 / dy) if dy else math.inf
    t_x = ((cx + 1 - x0) if dx > 0 else (x0 - cx)) * t_dx if dx else math.inf
    t_y = ((cy + 1 - y0) if dy > 0 else (y0 - cy)) * t_dy if dy else math.inf
    for _ in range(abs(ex - cx) + abs(ey - cy)):
        if math.isclose(t_x, t_y, abs_tol=1e-12):
            yield cx + step_x, cy
            yield cx, cy + step_y
            cx, cy, t_x, t_y = cx + step_x, cy + step_y, t_x + t_dx, t_y + t_dy
        elif t_x < t_y:
            cx, t_x = cx + step_x, t_x + t_dx
        else:
            cy, t_y = cy + step_y, t_y + t_dy
        yield cx, cy
        if (cx, cy) == (ex, ey):
            return


def track_tiles(segments: Iterable[list[tuple[float, float]]], z: int = ZOOM) -> set[Tile]:
    """Tiles covered by a track given as segments of (lat, lon) points."""
    out: set[Tile] = set()
    for segment in segments:
        coords = [to_tile_f(lat, lon, z) for lat, lon in segment]
        if len(coords) == 1:
            out.add((math.floor(coords[0][0]), math.floor(coords[0][1])))
        for a, b in zip(coords, coords[1:], strict=False):
            out.update(segment_tiles(a, b))
    return out


def max_square(tiles: set[Tile]) -> dict[str, int]:
    """Largest fully visited N×N block: {"size", "x", "y"} (x, y = top-left tile)."""
    best = {"size": 0, "x": 0, "y": 0}
    side: dict[Tile, int] = {}
    for x, y in sorted(tiles, key=lambda t: (t[1], t[0])):
        s = 1 + min(side.get((x - 1, y), 0), side.get((x, y - 1), 0), side.get((x - 1, y - 1), 0))
        side[(x, y)] = s
        if s > best["size"]:
            best = {"size": s, "x": x - s + 1, "y": y - s + 1}
    return best


def cluster(tiles: set[Tile]) -> set[Tile]:
    """Largest 4-connected group of tiles whose four neighbours are all visited."""
    inner = {(x, y) for x, y in tiles if {(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)} <= tiles}
    best: set[Tile] = set()
    seen: set[Tile] = set()
    for start in sorted(inner):
        if start in seen:
            continue
        group, queue = {start}, deque([start])
        seen.add(start)
        while queue:
            x, y = queue.popleft()
            for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if n in inner and n not in seen:
                    seen.add(n)
                    group.add(n)
                    queue.append(n)
        if len(group) > len(best):
            best = group
    return best


def next_square_gap(tiles: set[Tile], size: int) -> dict[str, object] | None:
    """The size×size window (touching a visited tile) needing the fewest new tiles; ties go north-west."""
    if not tiles or size < 1:
        return None
    rows: dict[int, list[int]] = {}
    for x, y in tiles:
        rows.setdefault(y, []).append(x)
    for xs in rows.values():
        xs.sort()

    def filled(x: int, y: int) -> int:
        total = 0
        for yy in range(y, y + size):
            xs = rows.get(yy)
            if xs:
                total += bisect_left(xs, x + size) - bisect_left(xs, x)
        return total

    candidates = {(x - i, y - j) for x, y in tiles for i in range(size) for j in range(size)}
    best = min(candidates, key=lambda c: (size * size - filled(*c), c[1], c[0]))
    missing = [(x, y) for y in range(best[1], best[1] + size) for x in range(best[0], best[0] + size) if (x, y) not in tiles]
    return {"size": size, "x": best[0], "y": best[1], "missing": len(missing), "missing_tiles": missing}
