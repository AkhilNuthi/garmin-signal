"""Zero-config ML worker: a generated token shared through a file, and the Settings toggle it polls."""
import os
import stat

import pytest

from app import database, settings_store


@pytest.fixture(autouse=True)
def no_env_token(monkeypatch):
    monkeypatch.delenv("ML_INGEST_TOKEN", raising=False)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_token_is_generated_once_and_persisted():
    first = settings_store.ml_ingest_token()
    assert len(first) >= 40
    assert settings_store.ml_ingest_token() == first
    with database.connection() as db:
        assert db.execute("SELECT value FROM secrets WHERE secret_key='ml_ingest_token'").fetchone()[0] == first


def test_env_token_wins(monkeypatch):
    settings_store.ml_ingest_token()
    monkeypatch.setenv("ML_INGEST_TOKEN", " from-env ")
    assert settings_store.ml_ingest_token() == "from-env"


def test_startup_writes_the_token_file_next_to_the_database(client, isolated_db):
    path = isolated_db.parent / "ml_ingest_token"
    assert path.read_text(encoding="utf-8").strip() == settings_store.ml_ingest_token()
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o640


def test_token_file_holds_the_env_token_when_set(monkeypatch, isolated_db):
    monkeypatch.setenv("ML_INGEST_TOKEN", "from-env")
    assert settings_store.write_ml_token_file().read_text(encoding="utf-8").strip() == "from-env"


def test_ml_config_needs_the_token_and_follows_the_preference(client):
    assert client.get("/api/v1/ml/config").status_code == 401
    assert client.get("/api/v1/ml/config", headers=bearer("wrong")).status_code == 401
    headers = bearer(settings_store.ml_ingest_token())
    assert client.get("/api/v1/ml/config", headers=headers).json() == {"enabled": False}
    client.put("/api/preferences", json={"forecasts_enabled": True})
    assert client.get("/api/v1/ml/config", headers=headers).json() == {"enabled": True}


def test_settings_report_forecasts_status(client):
    assert client.get("/api/settings").json()["forecasts"] == {"enabled": False, "last_prediction_at": None}
    data = client.put("/api/preferences", json={"forecasts_enabled": True}).json()
    assert data["forecasts"]["enabled"] is True
    batch = {"model": "steps_eta", "model_version": "persistence@2026-11-19",
             "predictions": [{"target": "steps", "target_date": "2026-11-20", "point": 9000}]}
    client.post("/api/v1/predictions", json=batch, headers=bearer(settings_store.ml_ingest_token()))
    stamp = client.get("/api/settings").json()["forecasts"]["last_prediction_at"]
    assert stamp and stamp.endswith("Z") and "T" in stamp
    assert client.put("/api/preferences", json={"forecasts_enabled": None}).json()["forecasts"]["enabled"] is False
    assert "token" not in client.get("/api/settings").text


def test_token_file_goes_to_the_shared_dir_when_set(monkeypatch, tmp_path):
    shared = tmp_path / "shared"
    monkeypatch.setenv("SIGNAL_SHARED_DIR", str(shared))
    assert settings_store.write_ml_token_file() == shared / "ml_ingest_token"


def test_generated_token_passes_the_password_gate(client, monkeypatch):
    monkeypatch.delenv("ML_INGEST_TOKEN", raising=False)
    from app import auth
    assert auth.ml_bearer_ok(f"Bearer {settings_store.ml_ingest_token()}")
    assert not auth.ml_bearer_ok("Bearer wrong")


def test_worker_reads_the_live_journey_with_its_token(client, monkeypatch):
    monkeypatch.delenv("ML_INGEST_TOKEN", raising=False)
    assert client.get("/api/v1/journey").status_code == 401
    ok = client.get("/api/v1/journey", headers={"Authorization": f"Bearer {settings_store.ml_ingest_token()}"})
    assert ok.status_code == 200 and ok.json() == client.get("/api/journey?mode=live").json()
