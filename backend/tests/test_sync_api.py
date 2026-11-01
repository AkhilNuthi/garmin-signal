import json

from fastapi.testclient import TestClient

from app import database, main


class FakeGarmin:
    def __init__(self):
        pass

    def sync(self, start_date, end_date):
        return ([{
            "activityId": 123,
            "startTimeLocal": end_date.isoformat() + " 07:00:00",
            "activityType": {"typeKey": "badminton"},
            "duration": 3600,
            "averageHR": 140,
            "activityName": "Evening badminton",
        }], [{"calendarDate": end_date.isoformat(), "lastNightAvg": 50, "sleepTimeSeconds": 25000}])


def test_sync_is_idempotent_and_keeps_partial_metrics(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "test.sqlite3")
    database.init_db()
    monkeypatch.setattr(main, "GarminClient", FakeGarmin)
    client = TestClient(main.app)

    first = client.post("/api/sync", json={"days": 7})
    second = client.post("/api/sync", json={"days": 7})

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["activities"] == 1
    assert first.json()["daily_records"] == 1
    with database.connection() as db:
        activities = db.execute("SELECT COUNT(*) FROM activities").fetchone()[0]
        metrics = db.execute("SELECT COUNT(*) FROM daily_metrics").fetchone()[0]
        raw = json.loads(db.execute("SELECT raw_json FROM activities").fetchone()[0])
    assert activities == 1
    assert metrics == 1
    assert raw["activityName"] == "Evening badminton"


def test_demo_is_read_only_for_results_and_rpe(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "test.sqlite3")
    database.init_db()
    client = TestClient(main.app)

    result = client.post("/api/results?mode=demo", json={
        "event_date": "2026-10-01", "distance_meters": 5000, "time_seconds": 1500,
    })
    note = client.put("/api/activities/demo-1/note?mode=demo", json={"rpe": 7, "note": "test"})

    assert result.status_code == 403
    assert note.status_code == 403


def test_demo_dashboard_has_synthetic_training_and_forecast():
    response = TestClient(main.app).get("/api/dashboard?mode=demo&days=90")
    assert response.status_code == 200
    payload = response.json()
    assert payload["activity_count"] > 0
    assert {"Run", "Badminton", "Football"}.issubset({sport["sport"] for sport in payload["sports"]})
    assert payload["forecast"]["available"] is True
    assert payload["observed_patterns"]

def test_sync_surfaces_upstream_api_failures(monkeypatch, tmp_path):
    from app.garmin import GarminApiError

    monkeypatch.setattr(database, "DB_PATH", tmp_path / "test.sqlite3")
    database.init_db()

    class FailingGarmin:
        def __init__(self):
            pass

        def sync(self, start_date, end_date):
            raise GarminApiError("Garmin data request failed (HTTP 503). Check Garmin Connect access and try again.", 503)

    monkeypatch.setattr(main, "GarminClient", FailingGarmin)
    response = TestClient(main.app).post("/api/sync", json={"days": 7})
    assert response.status_code == 502
    assert "HTTP 503" in response.json()["detail"]


def test_empty_live_dashboard_returns_empty_state(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "empty.sqlite3")
    database.init_db()
    response = TestClient(main.app).get("/api/dashboard?mode=live&days=90")
    assert response.status_code == 200
    data = response.json()
    assert data["activity_count"] == 0
    assert data["forecast"]["available"] is False


def test_health_requests_include_diagnostic_request_id():
    response = TestClient(main.app).get("/api/health")
    assert response.status_code == 200
    assert len(response.headers["x-request-id"]) == 12


def test_logs_endpoint_returns_structured_entries(monkeypatch, tmp_path):
    from app import observability

    log_file = tmp_path / "app.log"
    log_file.write_text('{"timestamp":"2026-10-28T12:00:00+00:00","level":"WARNING","message":"Garmin sync failed"}\n', encoding="utf-8")
    monkeypatch.setattr(observability, "LOG_FILE", log_file)
    response = TestClient(main.app).get("/api/logs?limit=10&level=WARNING")
    assert response.status_code == 200
    assert response.json()["entries"][0]["message"] == "Garmin sync failed"


def test_logs_endpoint_rejects_unsafe_filters():
    response = TestClient(main.app).get("/api/logs?level=secret")
    assert response.status_code == 422


def test_request_logs_template_paths_without_activity_ids():
    from app.observability import recent_logs

    response = TestClient(main.app).put("/api/activities/private-activity-id/note?mode=live", json={"rpe": 5, "note": ""})
    assert response.status_code == 404
    entry = next(row for row in reversed(recent_logs()) if row.get("request_id") == response.headers["x-request-id"])
    assert entry["route"] == "/api/activities/{activity_id}/note"
    assert "private-activity-id" not in str(entry)
