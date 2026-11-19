"""Read-only export for the ML service."""
from app import database


def seed():
    with database.connection() as db:
        for day, rhr in (("2026-11-10", 50), ("2026-11-12", 52), ("2026-11-11", 51)):
            db.execute("INSERT INTO daily_metrics(metric_date, resting_hr, raw_json) VALUES (?,?,?)", (day, rhr, '{"secret": "raw"}'))
        db.execute("INSERT INTO activities(activity_id, start_date, sport, name, raw_json) VALUES ('a1','2026-11-11','Run','Run','{\"lat\": 12.9}')")


def test_export_is_ordered_filtered_and_versioned(client):
    seed()
    body = client.get("/api/v1/export/daily", params={"since": "2026-11-11"}).json()
    assert body["export_version"] == 1 and body["date_key"] == "metric_date" and body["count"] == 2
    assert [r["metric_date"] for r in body["rows"]] == ["2026-11-11", "2026-11-12"]


def test_export_never_includes_raw_payloads(client):
    seed()
    for dataset in ("daily", "activities", "steps"):
        rows = client.get(f"/api/v1/export/{dataset}").json()["rows"]
        assert all("raw_json" not in row for row in rows)
    activity = client.get("/api/v1/export/activities").json()["rows"][0]
    assert "lat" not in str(activity)


def test_unknown_dataset_is_rejected(client):
    assert client.get("/api/v1/export/journal").status_code == 422
