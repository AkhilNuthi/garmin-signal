from app import database, repository, settings_store
from app.services import explorer, tracks
from app.services import tiles as T
from tests.test_auth import enable, stranger
from tests.test_tracks import seed


def put_track(aid, coords):
    with database.connection() as db:
        repository.upsert_track(db, aid, {"status": "ok", "segments": [tracks.encode(coords)], "points_raw": len(coords),
                                          "points_kept": len(coords), "bbox": (0, 0, 0, 0)})
        explorer.rebuild(db)


EAST = [(47.40, 8.50), (47.40, 8.56)]   # ~4.5 km east: several tiles
NORTH = [(47.40, 8.50), (47.46, 8.50)]


def test_demo_explorer_is_deterministic_and_complete(client):
    first, second = client.get("/api/explorer").json(), client.get("/api/explorer").json()
    assert first == second
    assert first["totals"]["tiles"] > 20 and first["totals"]["max_square"] >= 2
    assert first["methodology"]["id"] == "explorer" and len(first["weekly"]) == 12
    tiles = client.get("/api/explorer/tiles").json()
    assert len(tiles["tiles"]) == first["totals"]["tiles"] and tiles["max_square"]["size"] == first["totals"]["max_square"]
    heat = client.get("/api/explorer/heatmap", params={"sport": "Run"}).json()
    assert heat["lines"] and {line["sport"] for line in heat["lines"]} == {"Run"}
    assert all(len(line["date"]) == 10 for line in heat["lines"])  # ISO start date, for the replay
    assert client.get("/api/explorer/privacy-zones").json() == []


def test_demo_tiles_replay_in_first_visit_order(client):
    tiles = client.get("/api/explorer/tiles").json()
    rows = client.get("/api/explorer").json()
    firsts = sorted(t["first_date"] for t in tiles["tiles"])
    assert tiles["hidden"] == 0 and tiles["hidden_dates"] == []
    # Replaying up to the newest first visit reproduces the total; the earliest date unlocks at least one tile.
    assert len(firsts) == rows["totals"]["tiles"] and firsts[0] < firsts[-1]
    heat = client.get("/api/explorer/heatmap").json()["lines"]
    assert min(line["date"] for line in heat) <= firsts[0]


def test_demo_cards_carry_route_previews_and_badges(client):
    items = client.get("/api/activities", params={"days": 30, "limit": 50}).json()["items"]
    runs = [a for a in items if a["sport"] == "Run"]
    badminton = [a for a in items if a["sport"] == "Badminton"]
    assert runs and all(a["has_track"] and len(a["route_preview"][0]) <= explorer.PREVIEW_MAX_POINTS for a in runs)
    assert badminton and not any(a["has_track"] for a in badminton)
    badges = {b["id"]: b for b in client.get("/api/achievements").json()["badges"]}
    assert badges["square_one"]["category"] == "explorer" and "pathfinder" in badges
    track = client.get(f"/api/activities/{runs[0]['activity_id']}/track").json()
    assert track["lines"] and track["tiles_visited"] >= 1
    assert client.get(f"/api/activities/{badminton[0]['activity_id']}/track").status_code == 404


def test_live_explorer_late_older_track_takes_first_visit(client, frozen_today):
    seed([(1, 10, "running", True), (2, 12, "running", True)])
    put_track("2", EAST)
    with database.connection() as db:
        assert {t["first_activity_id"] for t in repository.get_explorer(db)["tiles"].values()} == {"2"}
    put_track("1", EAST + NORTH[1:])  # older activity, fetched later
    with database.connection() as db:
        state = repository.get_explorer(db)
    assert {t["first_activity_id"] for t in state["tiles"].values()} == {"1"}
    rows = {r["activity_id"]: r for r in state["activities"]}
    assert rows["2"]["new_tiles"] == 0 and rows["1"]["new_tiles"] == len(state["tiles"])
    view = client.get("/api/explorer", params={"mode": "live"}).json()
    assert view["totals"]["tiles"] == len(state["tiles"]) and view["totals"]["gps_activities"] == 2
    today = client.get("/api/today", params={"mode": "live"}).json()
    assert today["latest_activity"]["has_track"] and today["latest_activity"]["new_tiles"] == 0
    assert today["explorer_latest"] is None  # the only new ground (Nov 10) is older than 7 days


def test_privacy_zone_hides_geometry_and_tiles_but_not_counts(client, frozen_today):
    seed([(1, 10, "running", True)])
    put_track("1", [(47.40 + i * 0.0005, 8.50) for i in range(100)])
    before = client.get("/api/explorer", params={"mode": "live"}).json()["totals"]["tiles"]
    assert client.post("/api/explorer/privacy-zones", params={"mode": "demo"}, json={"lat": 47.40, "lon": 8.50, "radius_m": 500}).status_code == 403
    created = client.post("/api/explorer/privacy-zones", json={"lat": 47.40, "lon": 8.50, "radius_m": 500})
    assert created.status_code == 201
    lines = client.get("/api/activities/1/track", params={"mode": "live"}).json()["lines"]
    assert lines and all(lat > 47.4044 for line in lines for _, lat in line)  # 500 m ≈ 0.0045°
    heat = client.get("/api/explorer/heatmap", params={"mode": "live"}).json()["lines"]
    assert all(lat > 47.4044 for line in heat for _, lat in line["coords"])
    assert client.get("/api/explorer", params={"mode": "live"}).json()["totals"]["tiles"] == before
    shown = client.get("/api/explorer/tiles", params={"mode": "live"}).json()
    home = tuple(int(v) for v in T.to_tile_f(47.40, 8.50))
    assert shown["hidden"] >= 1 and len(shown["tiles"]) + shown["hidden"] == before
    assert shown["hidden_dates"] == ["2026-11-10"] * shown["hidden"]
    assert home not in {(t["x"], t["y"]) for t in shown["tiles"]}
    zone_id = created.json()["zone_id"]
    assert client.delete(f"/api/explorer/privacy-zones/{zone_id}").status_code == 204
    assert client.delete(f"/api/explorer/privacy-zones/{zone_id}").status_code == 404


def test_ml_export_has_explorer_counts_and_no_geometry(client, frozen_today):
    seed([(1, 10, "running", True), (2, 12, "walking", True)])
    put_track("1", EAST)
    put_track("2", NORTH)
    with database.connection() as db:
        repository.set_home(db, {"name": "Test", "lat": 47.4, "lon": 8.5, "country_code": "CH", "levels": {}})
    auth = {"Authorization": f"Bearer {settings_store.ml_ingest_token()}"}
    body = client.get("/api/v1/export/explorer", headers=auth).json()
    assert [r["date"] for r in body["rows"]] == ["2026-11-10", "2026-11-12"]
    assert set(body["rows"][0]) == {"date", "new_tiles", "explored_tiles_total", "max_square", "gps_activities"}
    for dataset in ("explorer", "activities"):
        keys = {k for row in client.get(f"/api/v1/export/{dataset}", headers=auth).json()["rows"] for k in row}
        assert not keys & {"x", "y", "lat", "lon", "segments", "segments_json", "route_preview", "raw_json"}
        assert not any("lat" in k or "lon" in k for k in keys)
    journey = client.get("/api/v1/journey", headers=auth).json()
    assert "lat" not in (journey.get("home") or {}) and "lon" not in (journey.get("home") or {})
    assert client.get("/api/today", params={"mode": "live"}).json()["explorer_latest"]["activity_id"] == "2"
    enable(client)
    assert stranger().get("/api/explorer/tiles", headers=auth, params={"mode": "live"}).status_code == 401


def test_tile_in_zone_uses_the_nearest_point_of_the_tile():
    x, y = (int(v) for v in T.to_tile_f(47.40, 8.50))
    west, south, east, north = T.tile_bounds(x, y)
    assert explorer.tile_in_zone((x, y), [{"lat": 47.40, "lon": 8.50, "radius_m": 100}])
    # A zone centred 300 m east of the tile's east edge reaches in only with a radius above 300 m.
    lon = east + 300 / (111_320 * 0.677)
    mid = (south + north) / 2
    assert not explorer.tile_in_zone((x, y), [{"lat": mid, "lon": lon, "radius_m": 250}])
    assert explorer.tile_in_zone((x, y), [{"lat": mid, "lon": lon, "radius_m": 350}])
    assert not explorer.tile_in_zone((x, y), [])


def test_targets_grow_the_square_and_point_at_the_nearest_new_tiles():
    block = {(x, y) for x in range(100, 103) for y in range(200, 203)} - {(102, 202)}
    gap = T.next_square_gap(block, 3)
    home = explorer._centre((101, 201), z=10)
    plan = explorer.targets(block, gap, [], home=home, z=10, nearest=3)
    assert plan["origin"] == "home"
    assert [(t["x"], t["y"]) for t in plan["square"]] == [(102, 202)]
    near = [(t["x"], t["y"]) for t in plan["nearest"]]
    assert near[0] == (102, 202) and len(near) == 3 and not set(near) & block
    assert plan["nearest"][0]["direction"] == "SE"  # x grows east, y grows south
    assert plan["nearest"][0]["km"] <= plan["nearest"][-1]["km"]
    # A privacy zone over home moves the origin off home, and tiles in a zone are never targets.
    lat, lon = explorer._centre((102, 202), z=10)
    zones = [{"lat": home[0], "lon": home[1], "radius_m": 100}, {"lat": lat, "lon": lon, "radius_m": 100}]
    hidden = explorer.targets(block, gap, zones, home=home, z=10, nearest=3)
    assert hidden["origin"] == "cluster" and hidden["square"] == []
    assert (102, 202) not in {(t["x"], t["y"]) for t in hidden["nearest"]}
    assert explorer.targets(set(), None, []) is None


def test_demo_tiles_carry_targets(client):
    tiles = client.get("/api/explorer/tiles").json()
    plan = tiles["targets"]
    visited = {(t["x"], t["y"]) for t in tiles["tiles"]}
    assert plan["origin"] == "cluster" and len(plan["nearest"]) == explorer.NEAREST_TARGETS
    assert [[t["x"], t["y"]] for t in plan["square"]] == tiles["gap"]["missing"]
    assert not {(t["x"], t["y"]) for t in plan["nearest"]} & visited


def test_demo_records_have_routes(client):
    records = client.get("/api/explorer/records").json()
    ids = [r["id"] for r in records]
    assert ids[:3] == ["fastest_pace", "longest_run", "most_climbing"] and "longest_walk" in ids
    for record in records:
        assert client.get(f"/api/activities/{record['activity_id']}/track").status_code == 200
    late = client.get("/api/explorer/records", params={"since": "2026-11-01"}).json()
    assert all(r["date"] >= "2026-11-01" for r in late)


def test_period_filter_limits_tiles_heatmap_and_totals(client, frozen_today):
    seed([(1, 10, "running", True), (2, 12, "walking", True)])
    put_track("1", EAST)
    put_track("2", NORTH)
    params = {"mode": "live", "since": "2026-11-12", "until": "2026-11-12"}
    everything = client.get("/api/explorer/tiles", params={"mode": "live"}).json()
    assert everything["period"] is None
    day = client.get("/api/explorer/tiles", params=params).json()
    north = T.track_tiles([NORTH])
    assert {(t["x"], t["y"]) for t in day["tiles"]} == north and day["targets"] is None
    # The shared start tile was first visited on Nov 10, so it is touched but not new in the period.
    assert day["period"] == {"since": "2026-11-12", "until": "2026-11-12", "tiles": len(north), "max_square": 1, "cluster": 0,
                             "gps_activities": 1, "new_tiles": len(north) - 1}
    heat = client.get("/api/explorer/heatmap", params=params).json()
    assert {line["activity_id"] for line in heat["lines"]} == {"2"}
    assert client.get("/api/explorer/heatmap", params={"mode": "live", "until": "2026-11-11"}).json()["count"] == 1
