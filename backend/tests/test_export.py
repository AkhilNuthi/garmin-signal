"""Read-only export for the ML service."""
import pytest

from app import database, settings_store


@pytest.fixture
def worker(client):
    client.headers["Authorization"] = f"Bearer {settings_store.ml_ingest_token()}"
    return client


def seed():
    with database.connection() as db:
        for day, rhr in (("2026-11-10", 50), ("2026-11-12", 52), ("2026-11-11", 51)):
            db.execute("INSERT INTO daily_metrics(metric_date, resting_hr, raw_json) VALUES (?,?,?)", (day, rhr, '{"secret": "raw"}'))
        db.execute("INSERT INTO activities(activity_id, start_date, sport, name, raw_json) VALUES ('a1','2026-11-11','Run','Run','{\"lat\": 12.9}')")


def test_export_is_ordered_filtered_and_versioned(worker):
    seed()
    body = worker.get("/api/v1/export/daily", params={"since": "2026-11-11"}).json()
    assert body["export_version"] == 1 and body["date_key"] == "metric_date" and body["count"] == 2
    assert [r["metric_date"] for r in body["rows"]] == ["2026-11-11", "2026-11-12"]


def test_export_never_includes_raw_payloads(worker):
    seed()
    for dataset in ("daily", "activities", "steps"):
        rows = worker.get(f"/api/v1/export/{dataset}").json()["rows"]
        assert all("raw_json" not in row for row in rows)
    activity = worker.get("/api/v1/export/activities").json()["rows"][0]
    assert "lat" not in str(activity)


def test_unknown_dataset_is_rejected(worker):
    assert worker.get("/api/v1/export/journal").status_code == 422


def test_export_needs_the_ml_token(client):
    assert client.get("/api/v1/export/daily").status_code == 401
    assert client.get("/api/v1/export/daily", headers={"Authorization": "Bearer wrong"}).status_code == 401
