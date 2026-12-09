# Explorer tiles (v1.0, grade B)

**Code:** [`tracks.py`](../../backend/app/services/tracks.py), [`tiles.py`](../../backend/app/services/tiles.py), [`explorer.py`](../../backend/app/services/explorer.py) · **Tests:** `test_tracks.py`, `test_tiles.py`, `test_explorer_api.py`

## From watch to track

- **Source:** Garmin's activity *details* endpoint (`geoPolylineDTO.polyline`), fetched during sync, up to 20 activities per sync, newest first. Indoor sports and activities without a start position are skipped.
- **Cleaning:** fixes marked invalid, at (0, 0) or beyond the Web Mercator latitude limit (±85.05°) are dropped. A fix implying more than 60 m/s since the previous one is a spike and is dropped. After five spikes in a row the new position is trusted. A jump of more than 1 km starts a new segment, so a GPS dropout never draws a straight line across town.
- **Simplification:** Douglas–Peucker (1973) with a 5 m tolerance in a local metre projection, capped at 4,000 points per activity by doubling the tolerance. Stored as Google encoded polylines (precision 1e-5°, about 1 m).

## Tiles

- **Grid:** the standard OpenStreetMap slippy-map tiles (Web Mercator) at **zoom 14**: about 2.4 km across at the equator, 1.5 km at 50° latitude.
- **Coverage:** each straight piece of a simplified track is traced through the grid with the Amanatides & Woo (1987) traversal, so fast or diagonal stretches skip no tile. A piece that passes exactly through a tile corner counts both side tiles.
- **First visit:** every rebuild replays all tracks in date order, so a tile's first visit belongs to the earliest activity that touched it, even when an older track arrives later.

## Derived numbers

| Number | Definition |
|---|---|
| Tiles | Distinct tiles any track has touched. |
| Max square | Side of the largest fully visited N×N block (dynamic programming over visited tiles). |
| Cluster | Size of the largest 4-connected group of tiles whose four neighbours are all visited. |
| Next square | The (N+1)×(N+1) window touching a visited tile that needs the fewest new tiles. |
| Milestone ETA | Tiles left to the next milestone (100, 250, 500, 1,000, …) divided by your daily rate of new tiles over the last 8 weeks. A plain extrapolation: new ground gets harder to find, so it is optimistic. |

These are geometric definitions used by the community "explorer tiles" game, computed exactly; the ETA is the only estimate.

## Targets

- **Square targets:** the missing tiles of the next-square window above: visiting all of them grows the max square to N+1. Other windows may need as many; ties go north-west.
- **Nearest new tiles:** the five unvisited tiles whose centres are closest to an origin, found ring by ring outwards (up to 50 tiles away). The origin is your home city's centre, unless a privacy zone covers it; then it is the middle of your cluster (or of all tiles when there is no cluster), so the list never points back at a hidden place.
- **Distances** are straight lines (haversine) from the origin to tile centres, rounded to 0.1 km, with an 8-point compass direction. Real routes are longer.
- Tiles touching a privacy zone are never targets.

## Records and periods

- **Records on the map** reuse the Training page's personal records (`training.personal_records`) over activities that have a GPS track: fastest pace on a run of 5 km or more, longest run, most climbing, plus the longest activity (by distance) of every other sport with a route. Picking one draws its privacy-trimmed track.
- **Year / month filter:** the map, tile layer, records and the four headline numbers switch to the tracks recorded in that period. The tiles are rebuilt from those tracks alone, so *tiles visited*, max square and cluster describe the period on its own; *first time* counts tiles whose first visit ever falls in it. Weekly momentum, milestones and targets stay all-time.

## Unlock replay

The map can replay itself: a scrubber runs from the first tile's first-visit date to the newest, and on each day shows only tiles first visited by then (those from the last 14 days glow) and the routes recorded by then. The running count adds tiles hidden by privacy zones by their first-visit date alone, so it ends at the true total. The square drawn during a replay is recomputed in the browser from the tiles shown, so with privacy zones it can be smaller than the real max square. Play takes about ten seconds whatever the span; with *prefers-reduced-motion* it moves in a dozen steps instead and nothing pulses.

## Privacy

- Tracks, tiles and maps stay in the local database and are shown only in this app.
- **Privacy zones** hide track points within the zone's radius from every map, route preview and track response. A simplified straight piece whose ends lie outside a zone can still cross it.
- **Tiles in a zone:** a tile is hidden when any part of it lies within a zone's radius (distance from the zone centre to the nearest point of the tile). Hidden tiles are left out of the tile map and the next-square gap, and the map says how many are hidden. **Counts stay honest:** tiles, max square, cluster, milestones and per-activity new tiles still include them, and the max-square outline is still drawn. Hiding is geometry-only: an empty tile surrounded by visited ones still shows that something is there, at tile (about 1.5–2.4 km) resolution.
- The ML export gets per-day counts only (`new_tiles`, `explored_tiles_total`, `max_square`, `gps_activities`), never tile ids or coordinates.

## Limitations

- Tiles crossing the antimeridian (±180°) are not handled.
- Garmin downsamples tracks longer than 10,000 points before Signal sees them.
