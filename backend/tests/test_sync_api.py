import json

from app import database
from app.api import routes_sync
from app.garmin import GarminApiError
from tests import fixtures as fx


class FakeGarmin:
    """In-memory stand-in for GarminClient with per-source failure injection."""

    def __init__(self, fail: dict[str, int] | None = None):
        self.fail = fail or {}
        self.calls: list[tuple[str, str, str]] = []

    def _maybe_fail(self, source):
        if source in self.fail:
            raise GarminApiError(f"{source} failed (HTTP {self.fail[source]})", self.fail[source])

    def _rows(self, source, start, end, row):
        self.calls.append((source, start.isoformat(), end.isoformat()))
        self._maybe_fail(source)
        return [{**row, "calendarDate": end.isoformat()}]

    def activities(self, start, end):
        self.calls.append(("activities", start.isoformat(), end.isoformat()))
        self._maybe_fail("activities")
        return [{"activityId": 123, "startTimeLocal": end.isoformat() + " 19:00:00", "activityType": {"typeKey": "badminton"},
                 "duration": 3600, "averageHR": 140, "activityName": "Evening badminton", "ownerFullName": "Private"}]

    def wellness_sources(self):
        return {
            "summary": lambda s, e: self._rows("summary", s, e, fx.SUMMARY),
            "sleep": lambda s, e: self._rows("sleep", s, e, fx.SLEEP),
            "hrv": lambda s, e: self._rows("hrv", s, e, fx.HRV),
            "body_battery": lambda s, e: self._rows("body_battery", s, e, fx.BODY_BATTERY),
        }

    def vo2max(self, start, end):
        self.calls.append(("vo2max", start.isoformat(), end.isoformat()))
        self._maybe_fail("vo2max")
        return [{"generic": {**fx.VO2MAX["generic"], "calendarDate": end.isoformat()}}]

    def daily_steps(self, start, end):
        self.calls.append(("steps", start.isoformat(), end.isoformat()))
        return [{"calendarDate": start.isoformat(), "totalSteps": 8000, "stepGoal": 9000}]


def use_fake(monkeypatch, fake):
    monkeypatch.setattr(routes_sync, "_client", lambda: fake)
    return fake


def test_sync_is_idempotent_scrubbed_and_fills_new_columns(client, monkeypatch, frozen_today):
    use_fake(monkeypatch, FakeGarmin())
    first = client.post("/api/sync", json={"days": 7})
    second = client.post("/api/sync", json={"days": 7})
    assert first.status_code == 200 and second.status_code == 200
    assert first.json()["activities"] == 1
    assert {s["stream"] for s in first.json()["streams"]} == {"activities", "wellness", "vo2max"}
    with database.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM activities").fetchone()[0] == 1
        raw = json.loads(db.execute("SELECT raw_json FROM activities").fetchone()[0])
        day = db.execute("SELECT sleep_score, resting_hr, vo2max FROM daily_metrics WHERE metric_date=?", (frozen_today.isoformat(),)).fetchone()
        steps = db.execute("SELECT steps, source FROM daily_steps WHERE step_date=?", (frozen_today.isoformat(),)).fetchone()
    assert raw["activityName"] == "Evening badminton" and "ownerFullName" not in raw
    assert tuple(day) == (76, 43, 51.3)
    assert tuple(steps) == (6413, "daily_summary")


def test_second_sync_is_incremental(client, monkeypatch, frozen_today):
    fake = use_fake(monkeypatch, FakeGarmin())
    client.post("/api/sync", json={"days": 60})
    fake.calls.clear()
    client.post("/api/sync", json={"days": 60})
    activity_windows = [c for c in fake.calls if c[0] == "activities"]
    assert activity_windows == [("activities", "2026-11-14", "2026-11-17")]


def test_missing_wellness_endpoint_keeps_previously_stored_data(client, monkeypatch, frozen_today):
    use_fake(monkeypatch, FakeGarmin())
    client.post("/api/sync", json={"days": 7})
    use_fake(monkeypatch, FakeGarmin(fail={"sleep": 404}))
    response = client.post("/api/sync", json={"days": 7, "full": True})
    wellness = next(s for s in response.json()["streams"] if s["stream"] == "wellness")
    assert wellness["skipped_sources"] == ["sleep"]
    with database.connection() as db:
        score = db.execute("SELECT sleep_score FROM daily_metrics WHERE metric_date=?", (frozen_today.isoformat(),)).fetchone()[0]
    assert score == 76


def test_vo2max_failure_does_not_fail_the_sync(client, monkeypatch, frozen_today):
    use_fake(monkeypatch, FakeGarmin(fail={"vo2max": 500}))
    response = client.post("/api/sync", json={"days": 7})
    assert response.status_code == 200
    vo2 = next(s for s in response.json()["streams"] if s["stream"] == "vo2max")
    assert "HTTP 500" in vo2["error"]


def test_sync_surfaces_upstream_api_failures(client, monkeypatch):
    use_fake(monkeypatch, FakeGarmin(fail={"activities": 503}))
    response = client.post("/api/sync", json={"days": 7})
    assert response.status_code == 502
    assert "HTTP 503" in response.json()["detail"]


def test_concurrent_sync_is_rejected(client, monkeypatch):
    from app.services import sync as sync_service

    use_fake(monkeypatch, FakeGarmin())
    assert sync_service._lock.acquire(blocking=False)
    try:
        assert client.post("/api/sync", json={"days": 7}).status_code == 409
    finally:
        sync_service._lock.release()


def test_steps_backfill_requires_start_date_then_skips_known_chunks(client, monkeypatch, frozen_today):
    fake = use_fake(monkeypatch, FakeGarmin())
    monkeypatch.setattr("app.services.sync.time.sleep", lambda _: None)
    assert client.post("/api/sync/steps", json={}).status_code == 400
    client.put("/api/preferences", json={"journey_start_date": "2026-09-01"})
    first = client.post("/api/sync/steps", json={}).json()
    assert first["chunks_fetched"] == 3 and first["days_written"] == 3
    assert [c[1] for c in fake.calls] == ["2026-09-01", "2026-09-29", "2026-10-27"]


def test_demo_is_read_only(client):
    assert client.post("/api/results?mode=demo", json={"event_date": "2026-10-01", "distance_meters": 5000, "time_seconds": 1500}).status_code == 403
    assert client.put("/api/activities/demo-1/note?mode=demo", json={"rpe": 7, "note": "test"}).status_code == 403
    assert client.put("/api/journal/2026-11-01?mode=demo", json={"mood": 3}).status_code == 403


def test_health_requests_include_diagnostic_request_id(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert len(response.headers["x-request-id"]) == 12


def test_logs_endpoint_returns_structured_entries(client, monkeypatch, tmp_path):
    from app import observability

    log_file = tmp_path / "app.log"
    log_file.write_text('{"timestamp":"2026-10-28T12:00:00+00:00","level":"WARNING","message":"Garmin sync failed"}\n', encoding="utf-8")
    monkeypatch.setattr(observability, "LOG_FILE", log_file)
    response = client.get("/api/logs?limit=10&level=WARNING")
    assert response.status_code == 200
    assert response.json()["entries"][0]["message"] == "Garmin sync failed"


def test_logs_endpoint_rejects_unsafe_filters(client):
    assert client.get("/api/logs?level=secret").status_code == 422


def test_request_logs_template_paths_without_activity_ids(client):
    from app.observability import recent_logs

    response = client.put("/api/activities/private-activity-id/note?mode=live", json={"rpe": 5, "note": ""})
    assert response.status_code == 404
    entry = next(row for row in reversed(recent_logs()) if row.get("request_id") == response.headers["x-request-id"])
    assert entry["route"] == "/api/activities/{activity_id}/note"
    assert "private-activity-id" not in str(entry)


def _wait_for_finish(client, timeout=5.0):
    import time
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = client.get("/api/sync/progress").json()
        if not state["running"]:
            return state
        time.sleep(0.02)
    raise AssertionError("background sync did not finish")


def test_background_sync_reports_progress_per_stage(client, monkeypatch, frozen_today):
    use_fake(monkeypatch, FakeGarmin())
    client.put("/api/preferences", json={"journey_start_date": "2026-09-01"})
    assert client.post("/api/sync/start", json={"full": True, "days": 60, "steps": True}).status_code == 202
    state = _wait_for_finish(client)
    assert state["error"] is None and state["result"]["sync"]["activities"] == 1
    stages = {s["name"]: s for s in state["stages"]}
    assert set(stages) == {"activities", "wellness", "vo2max", "steps"}
    assert all(s["done"] == s["total"] > 0 for s in stages.values())
    assert state["result"]["steps"]["coverage_days"] > 0


def test_background_sync_records_errors_and_refuses_overlap(client, monkeypatch, frozen_today):
    from app.services import sync as sync_service
    use_fake(monkeypatch, FakeGarmin(fail={"activities": 401}))
    client.post("/api/sync/start", json={})
    state = _wait_for_finish(client)
    assert state["running"] is False and "activities failed" in state["error"]

    with sync_service._lock:
        assert client.post("/api/sync/start", json={}).status_code == 409
