"""Home location: geodesy golden values, the mocked OpenStreetMap lookup, journey milestones and the API."""
import math
from datetime import timedelta

import pytest
import requests

from app.services import geo, journey
from tests.conftest import FROZEN_TODAY as TODAY

BENGALURU = (12.9767936, 77.590082)
QUARTER_M = math.pi / 2 * geo.EARTH_RADIUS_M
_ORIGINAL_LOOKUP = geo.lookup


def square(lon, lat, size):
    return {"type": "Polygon", "coordinates": [[[lon, lat], [lon + size, lat], [lon + size, lat + size], [lon, lat + size], [lon, lat]]]}


# --- geodesy ------------------------------------------------------------------------------------

def test_haversine_bengaluru_to_chennai_is_about_290_km():
    assert geo.haversine_m(*BENGALURU, 13.0827, 80.2707) / 1000 == pytest.approx(290, abs=5)


def test_one_degree_of_arc_is_111_km_on_the_mean_sphere():
    assert geo.haversine_m(0, 0, 0, 1) == pytest.approx(2 * math.pi * geo.EARTH_RADIUS_M / 360, rel=1e-9)


def test_destination_quarter_way_east_along_the_equator():
    lat, lon = geo.destination(0, 0, 90, QUARTER_M)
    assert lat == pytest.approx(0, abs=1e-9) and lon == pytest.approx(90, abs=1e-9)


def test_destination_after_a_full_great_circle_returns_home():
    lat, lon = geo.destination(*BENGALURU, 90, 4 * QUARTER_M)
    assert lat == pytest.approx(BENGALURU[0], abs=1e-6) and lon == pytest.approx(BENGALURU[1], abs=1e-6)


def test_great_circle_heading_east_from_bengaluru_crosses_the_equator_halfway():
    # A great circle leaving at bearing 90° reaches its southern extreme a quarter of the way,
    # and mirrors the start latitude halfway round.
    lat, _ = geo.destination(*BENGALURU, 90, 2 * QUARTER_M)
    assert lat == pytest.approx(-BENGALURU[0], abs=1e-6)


def test_perimeter_sums_exterior_rings_and_ignores_points():
    one = geo.perimeter_m(square(0, 0, 1))
    assert one == pytest.approx(4 * 111_195, rel=0.01)
    two = geo.perimeter_m({"type": "MultiPolygon", "coordinates": [square(0, 0, 1)["coordinates"], square(10, 0, 1)["coordinates"]]})
    assert two == pytest.approx(2 * one, rel=1e-6)
    assert geo.perimeter_m({"type": "Point", "coordinates": [0, 0]}) is None


def test_simplify_drops_collinear_points_and_keeps_rings_closed():
    ring = [[x / 10, 0] for x in range(11)] + [[1, 1], [0, 1], [0, 0]]
    out = geo.simplify({"type": "Polygon", "coordinates": [ring]}, 0.01)
    simplified = out["coordinates"][0][0]
    assert simplified[0] == simplified[-1] and len(simplified) == 5


def test_city_ladder_grows_geometrically_with_real_cities():
    ladder = geo.city_ladder(*BENGALURU, "Bengaluru")
    distances = [c["distance_m"] for c in ladder]
    assert distances == sorted(distances) and distances[0] >= geo.LANDMARK_MIN_M
    assert any(c["place"] == "Chennai" for c in ladder)
    # the most prominent city in a band wins, so minor towns don't become landmarks
    assert not any(c["place"] == "Sholapur" for c in ladder) and any(c["place"] == "Mumbai" for c in ladder)
    assert all(c["name"].startswith("Bengaluru → ") for c in ladder)


# --- lookup -------------------------------------------------------------------------------------

class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


def fake_get(calls):
    def get(url, params, headers, timeout):
        calls.append(params)
        if "q" in params:
            return FakeResponse([{"lat": "12.97", "lon": "77.59", "name": "Bengaluru", "osm_type": "relation", "osm_id": 1,
                                  "display_name": "Bengaluru, Karnataka, India", "geojson": square(77.5, 12.9, 0.2),
                                  "address": {"city": "Bengaluru", "state": "Karnataka", "country": "India", "country_code": "in"}}])
        if "state" in params:
            return FakeResponse([{"name": "Karnataka", "osm_type": "relation", "osm_id": 2, "geojson": square(74, 11.5, 4)}])
        return FakeResponse([{"name": "India", "osm_type": "relation", "osm_id": 3, "geojson": square(68, 8, 25)}])
    return get


def test_lookup_resolves_three_levels_politely():
    calls, sleeps = [], []
    home = geo.lookup("Bengaluru", get=fake_get(calls), sleep=sleeps.append)
    assert [c.get("q") or c.get("state") or c.get("country") for c in calls] == ["Bengaluru", "Karnataka", "India"]
    assert [c["polygon_threshold"] for c in calls] == [0.0005, 0.001, 0.005]
    assert len(sleeps) == 3 and all(s >= 1 for s in sleeps)  # Nominatim policy: ≤ 1 request per second
    assert home["name"] == "Bengaluru" and home["country_code"] == "IN"
    city, state, country = (home["levels"][k] for k in ("city", "state", "country"))
    assert city["perimeter_m"] < state["perimeter_m"] < country["perimeter_m"]
    assert city["outline"]["type"] == "MultiPolygon"


def test_lookup_reports_unknown_places_as_404():
    with pytest.raises(geo.GeoLookupError) as err:
        geo.lookup("Nowhere", get=lambda *a, **k: FakeResponse([]), sleep=lambda s: None)
    assert err.value.status == 404


def test_lookup_network_failures_become_lookup_errors():
    def broken(*args, **kwargs):
        raise requests.ConnectionError("offline")
    with pytest.raises(geo.GeoLookupError) as err:
        geo.lookup("Bengaluru", get=broken, sleep=lambda s: None)
    assert err.value.status == 502


# --- journey ------------------------------------------------------------------------------------

def home_record(city_m=150_000, state_m=4_300_000, country_m=20_000_000):
    level = lambda name, m: {"name": name, "perimeter_m": m, "osm_id": "x"}  # noqa: E731
    return {"name": "Bengaluru", "lat": BENGALURU[0], "lon": BENGALURU[1], "country_code": "IN",
            "levels": {"city": level("Bengaluru", city_m), "state": level("Karnataka", state_m), "country": level("India", country_m)}}


def test_geo_milestones_run_city_state_country_then_earth():
    view = journey.journey_view([], [], {}, today=TODAY, home=home_record())
    assert [m["id"] for m in view["geo_milestones"]] == ["city", "state", "country", "earth"]
    assert view["geo_milestones"][0]["name"] == "Around Bengaluru"
    assert view["geo_milestones"][-1]["distance_m"] == journey.EARTH_CIRCUMFERENCE_M


def test_geo_milestones_are_ordered_by_distance_even_when_a_country_outmeasures_the_earth():
    view = journey.journey_view([], [], {}, today=TODAY, home=home_record(country_m=60_000_000))
    assert [m["id"] for m in view["geo_milestones"]] == ["city", "state", "earth", "country"]


def test_city_perimeter_is_reached_on_the_day_it_is_crossed():
    days = [{"step_date": (TODAY - timedelta(days=i)).isoformat(), "steps": 10_000, "distance_m": 8_000} for i in range(30)]
    view = journey.journey_view(days, [], {}, today=TODAY, home=home_record())
    city = view["geo_milestones"][0]
    # 8 km/day crosses 150 km on the 19th day of data
    assert city["reached_on"] == days[-19]["step_date"] and city["eta"] is None
    assert city["times"] == pytest.approx(240_000 / 150_000, abs=0.001)
    assert view["next_geo_milestone"]["id"] == "state"
    assert view["next_geo_milestone"]["eta"] == (TODAY + timedelta(days=int((4_300_000 - 240_000) / 8_000) + 1)).isoformat()
    assert any("Around Bengaluru" in f["label"] and f["value"] == "1.6×" for f in view["fun_facts"])


def test_home_landmarks_use_real_cities_and_keep_earth_and_moon():
    view = journey.journey_view([], [], {}, today=TODAY, home=home_record())
    assert view["next_landmark"]["name"] == "A marathon"
    view = journey.journey_view([{"step_date": TODAY.isoformat(), "steps": 100_000, "distance_m": 80_000}], [], {}, today=TODAY,
                                home=home_record())
    assert view["next_landmark"]["name"].startswith("Bengaluru → ")


def test_without_home_the_journey_keeps_generic_landmarks():
    view = journey.journey_view([], [], {}, today=TODAY)
    assert view["home"] is None and view["geo_milestones"] == [] and view["next_geo_milestone"] is None


# --- API ----------------------------------------------------------------------------------------

def test_home_api_saves_reads_and_clears(client, monkeypatch):
    calls = []
    monkeypatch.setattr(geo, "lookup", lambda q: _ORIGINAL_LOOKUP(q, get=fake_get(calls), sleep=lambda s: None))
    saved = client.put("/api/home?mode=live", json={"query": "  Bengaluru  "})
    assert saved.status_code == 200 and calls[0]["q"] == "Bengaluru"
    home = client.get("/api/home?mode=live").json()["home"]
    assert home["levels"]["state"]["outline"]["type"] == "MultiPolygon"
    journey_home = client.get("/api/journey?mode=live").json()["home"]
    assert journey_home["name"] == "Bengaluru" and "outline" not in journey_home["levels"]["city"]
    assert client.delete("/api/home?mode=live").status_code == 204
    assert client.get("/api/home?mode=live").json()["home"] is None


def test_home_api_is_read_only_in_demo_and_validates_input(client):
    assert client.put("/api/home?mode=demo", json={"query": "Bengaluru"}).status_code == 403
    assert client.put("/api/home?mode=live", json={"query": " "}).status_code == 422
    assert client.get("/api/home?mode=demo").json() == {"home": None}


def test_home_api_surfaces_lookup_errors(client, monkeypatch):
    def missing(query):
        raise geo.GeoLookupError("no such place", status=404)
    monkeypatch.setattr(geo, "lookup", missing)
    response = client.put("/api/home?mode=live", json={"query": "Atlantis"})
    assert response.status_code == 404 and "no such place" in response.json()["detail"]


def test_suggestions_cover_indian_towns_and_ignore_case_and_accents():
    assert geo.suggest("mangal")[0]["label"] == "Mangaluru, Karnataka, India"
    assert geo.suggest("BENGAL")[0]["label"] == "Bengaluru, Karnataka, India"
    assert geo.suggest("sao paulo")[0]["country"] == "Brazil"
    assert geo.suggest("b") == [] and len(geo.suggest("ma", limit=5)) == 5


def test_suggest_api(client):
    items = client.get("/api/home/suggest", params={"q": "hubbal"}).json()["items"]
    assert items[0]["label"] == "Hubballi, Karnataka, India"
