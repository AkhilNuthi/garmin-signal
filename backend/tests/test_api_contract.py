import pytest

READ_ENDPOINTS = [
    "/api/today", "/api/journal", "/api/journal?month=2026-10", "/api/journal/heatmap", "/api/journal/heatmap?metric=steps",
    "/api/journal/2026-11-10", "/api/training", "/api/training?days=30&sport=Run", "/api/activities?limit=5",
    "/api/recovery", "/api/recovery?days=90", "/api/journey", "/api/achievements", "/api/results",
]


@pytest.mark.parametrize("path", READ_ENDPOINTS)
@pytest.mark.parametrize("mode", ["demo", "live"])
def test_every_read_endpoint_works_in_both_modes(client, frozen_today, path, mode):
    separator = "&" if "?" in path else "?"
    response = client.get(f"{path}{separator}mode={mode}")
    assert response.status_code == 200, response.text


def test_demo_today_tells_a_complete_story(client, frozen_today):
    data = client.get("/api/today?mode=demo").json()
    assert data["readiness"]["score"] is not None and len(data["readiness"]["components"]) == 5
    assert data["sleep"]["stages"]["deep"] and data["steps"]["value"] and data["latest_activity"]["te_label"]
    assert len(data["week"]) == 7 and data["journey"]["configured"] is True


def test_demo_journey_has_unlocked_and_upcoming_milestones(client, frozen_today):
    data = client.get("/api/journey?mode=demo").json()
    reached = [m for m in data["milestones"] if m["reached_on"]]
    assert 1 <= len(reached) < 5 and data["next_milestone"]["eta"]


def test_journal_entry_lifecycle(client, frozen_today):
    body = {"mood": 4, "energy": 2, "note": "  Hill reps hurt  ", "tags": ["Sore", "sore", "travel"]}
    saved = client.put("/api/journal/2026-11-16?mode=live", json=body)
    assert saved.status_code == 200
    assert saved.json()["note"] == "Hill reps hurt" and saved.json()["tags"] == ["sore", "travel"]
    month = client.get("/api/journal?mode=live&month=2026-11").json()
    assert next(d for d in month["days"] if d["date"] == "2026-11-16")["entry"]["mood"] == 4
    assert client.get("/api/journal/2026-11-16?mode=live").json()["entry"]["energy"] == 2
    assert client.delete("/api/journal/2026-11-16?mode=live").status_code == 204
    assert client.delete("/api/journal/2026-11-16?mode=live").status_code == 404


@pytest.mark.parametrize("body", [{"mood": 0}, {"mood": 6}, {"note": "x" * 2001}, {"tags": ["t"] * 9}])
def test_journal_entry_validation(client, frozen_today, body):
    assert client.put("/api/journal/2026-11-16?mode=live", json=body).status_code == 422


def test_future_days_are_rejected(client, frozen_today):
    assert client.put("/api/journal/2026-11-18?mode=live", json={"mood": 3}).status_code == 422
    assert client.get("/api/journal/2026-11-18?mode=demo").status_code == 404


def test_preferences_patch_only_touches_sent_fields(client, frozen_today):
    client.put("/api/preferences", json={"garmin_10k_minutes": 52.5, "journey_start_date": "2025-03-01"})
    patched = client.put("/api/preferences", json={"stride_length_cm": 78}).json()
    assert patched["garmin_10k_minutes"] == 52.5 and patched["journey_start_date"] == "2025-03-01" and patched["stride_length_cm"] == 78
    cleared = client.put("/api/preferences", json={"garmin_10k_minutes": None}).json()
    assert cleared["garmin_10k_minutes"] is None and cleared["journey_start_date"] == "2025-03-01"
    assert client.put("/api/preferences", json={"journey_start_date": "2030-01-01"}).status_code == 422


def test_results_can_be_added_and_deleted(client):
    created = client.post("/api/results?mode=live", json={"event_date": "2026-10-01", "distance_meters": 5000, "time_seconds": 1500}).json()
    assert client.delete(f"/api/results/{created['result_id']}?mode=live").status_code == 204
    assert client.get("/api/results?mode=live").json() == []


def test_settings_report_schema_and_sync_state(client):
    data = client.get("/api/settings").json()
    assert data["schema_version"] == 10 and data["live_configured"] is False and data["sync"] == []


def test_spa_fallback_serves_client_routes_but_not_unknown_api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    (tmp_path / "index.html").write_text("<div id=root></div>", encoding="utf-8")
    monkeypatch.setattr(main, "STATIC_DIR", tmp_path)
    with TestClient(main.create_app()) as spa:
        assert spa.get("/journal").text == "<div id=root></div>"
        assert spa.get("/api/nope").status_code == 404
        assert spa.get("/missing.js").status_code == 404
