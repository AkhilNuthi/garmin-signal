import math

import pytest

from app import database, repository
from app.garmin import GarminApiError
from app.services import normalize as norm
from app.services import sync, tracks
from app.services.geo import haversine_m

T0 = 1_763_400_000_000  # epoch ms


def pts(coords, step_s=5, **extra):
    return [{"lat": lat, "lon": lon, "time": T0 + i * step_s * 1000, "valid": True, **extra} for i, (lat, lon) in enumerate(coords)]


def line(n, lat=12.97, lon=77.59, dlon=0.0001):
    return [(lat, lon + i * dlon) for i in range(n)]


def test_polyline_round_trip_matches_reference():
    # Google's documented example.
    sample = [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]
    assert tracks.encode(sample) == "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
    assert tracks.decode(tracks.encode(sample)) == sample


def test_clean_drops_invalid_fixes_and_spikes():
    raw = pts(line(10))
    raw[3] = {**raw[3], "lat": 0.0, "lon": 0.0}
    raw[5] = {**raw[5], "valid": False}
    raw[7] = {**raw[7], "lat": raw[7]["lat"] + 0.05}  # ~5.5 km in 5 s
    raw.append({"lat": None, "lon": 1})
    [segment] = tracks.clean(raw)
    assert len(segment) == 7


def test_clean_splits_at_long_gaps_and_recovers_after_repeated_spikes():
    far = [(13.07, 77.59 + i * 0.0001) for i in range(5)]
    raw = pts(line(5)) + [{**p, "time": p["time"] + 3_600_000} for p in pts(far)]  # 11 km later, an hour later
    assert [len(s) for s in tracks.clean(raw)] == [5, 5]
    # Teleport with no gap in time: first SPIKE_RESET fixes are dropped, then the new place is trusted.
    teleport = pts(line(3) + far + far, step_s=1)
    assert [len(s) for s in tracks.clean(teleport)] == [3, 10 - tracks.SPIKE_RESET]


def test_simplify_respects_tolerance_and_cap():
    wiggle = [(12.97 + 0.00002 * math.sin(i), 77.59 + i * 0.0001) for i in range(500)]  # ±2 m wobble
    simple = tracks.simplify(wiggle)
    assert simple[0] == wiggle[0] and simple[-1] == wiggle[-1] and len(simple) < 10
    corner = line(50) + [(12.97 + i * 0.0001, 77.59 + 49 * 0.0001) for i in range(1, 50)]
    assert len(tracks.simplify(corner)) == 3
    zigzag = [(12.97 + (0.001 if i % 2 else 0), 77.59 + i * 0.001) for i in range(300)]
    capped = tracks.simplify_track([zigzag], cap=100)
    assert sum(map(len, capped)) <= 100


def test_build_track_from_details_payload():
    payload = {"geoPolylineDTO": {"polyline": pts(line(200))}}
    track = tracks.build_track(payload)
    assert track["status"] == "ok" and track["points_raw"] == 200 and track["points_kept"] == 2
    [decoded] = [tracks.decode(s) for s in track["segments"]]
    assert haversine_m(*decoded[0], 12.97, 77.59) < 1.5
    assert tracks.build_track({"geoPolylineDTO": None})["status"] == "no_gps"
    assert tracks.build_track(None)["status"] == "no_gps"


# --- sync -------------------------------------------------------------------------------------

def seed(activities):
    rows = [norm.normalize_activity({"activityId": aid, "startTimeLocal": f"2026-11-{day:02d} 07:00:00",
                                     "activityType": {"typeKey": kind}, "duration": 1800, "activityName": "x",
                                     **({"startLatitude": 12.97, "startLongitude": 77.59} if gps else {})})
            for aid, day, kind, gps in activities]
    with database.connection() as db:
        repository.upsert_activities(db, rows)


class Details:
    def __init__(self, fail=None):
        self.fail, self.calls = fail or {}, []

    def activity_details(self, activity_id):
        self.calls.append(activity_id)
        if activity_id in self.fail:
            code = self.fail[activity_id]
            raise GarminApiError(f"HTTP {code}", code)
        return {"geoPolylineDTO": {"polyline": pts(line(20))}}


def statuses():
    with database.connection() as db:
        return dict(db.execute("SELECT activity_id, status FROM activity_tracks").fetchall())


@pytest.fixture
def seeded():
    seed([(1, 10, "running", True), (2, 11, "badminton", True), (3, 12, "walking", True),
          (4, 13, "running", False), (5, 14, "soccer", True)])


def test_sync_tracks_newest_first_with_limit_and_skips_non_gps(seeded, frozen_today):
    client, sleeps = Details(), []
    report = sync._sync_tracks(client, frozen_today, limit=2, sleep=sleeps.append)
    assert client.calls == ["5", "3"] and report.rows == 2 and sleeps == [1.0]
    sync._sync_tracks(client, frozen_today, sleep=sleeps.append)
    assert client.calls == ["5", "3", "1"]
    assert sync._sync_tracks(client, frozen_today) is None  # nothing left
    with database.connection() as db:
        assert [t["activity_id"] for t in repository.list_tracks(db)] == ["1", "3", "5"]


def test_sync_tracks_404_is_permanent_and_errors_retry_three_times(seeded, frozen_today):
    client = Details(fail={"5": 404, "3": 500})
    for _ in range(4):
        sync._sync_tracks(client, frozen_today, sleep=lambda s: None)
    assert statuses() == {"5": "unavailable", "3": "error", "1": "ok"}
    assert client.calls.count("5") == 1 and client.calls.count("3") == 3


def test_sync_tracks_stops_on_rate_limit_and_resumes(seeded, frozen_today):
    report = sync._sync_tracks(Details(fail={"3": 429}), frozen_today, sleep=lambda s: None)
    assert report.error and statuses() == {"5": "ok"}
    sync._sync_tracks(Details(), frozen_today, sleep=lambda s: None)
    assert statuses() == {"5": "ok", "3": "ok", "1": "ok"}


def test_tracks_can_be_switched_off(seeded, frozen_today, client):
    assert client.get("/api/settings").json()["tracks_enabled"] is True
    with database.connection() as db:
        repository.set_preference(db, "tracks_enabled", False)
    assert sync._sync_tracks(Details(), frozen_today) is None
    assert client.get("/api/settings").json()["tracks_enabled"] is False
