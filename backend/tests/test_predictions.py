"""Predictions inbox: token auth, validation and replace-on-repost."""
import pytest

BATCH = {
    "model": "recovery_next_day", "model_version": "2026.11.20-1", "coverage": 0.8, "baseline_skill": 0.82,
    "predictions": [
        {"target": "hrv_ln_rmssd", "target_date": "2026-11-21", "point": 3.9, "lo": 3.7, "hi": 4.1},
        {"target": "resting_hr", "target_date": "2026-11-21", "point": 48, "lo": 45, "hi": 51},
    ],
}


@pytest.fixture
def token(monkeypatch):
    monkeypatch.setenv("ML_INGEST_TOKEN", "s3cret")
    return {"Authorization": "Bearer s3cret"}


def test_generated_token_authorises_when_no_env_token_is_set(client, monkeypatch):
    monkeypatch.delenv("ML_INGEST_TOKEN", raising=False)
    from app import settings_store

    generated = {"Authorization": f"Bearer {settings_store.ml_ingest_token()}"}
    assert client.post("/api/v1/predictions", json=BATCH, headers=generated).json() == {"stored": 2}
    assert client.post("/api/v1/predictions", json=BATCH, headers={"Authorization": "Bearer anything"}).status_code == 401


@pytest.mark.parametrize("header", [None, "Bearer wrong", "s3cret", "Basic s3cret"])
def test_wrong_or_missing_token_is_rejected(client, token, header):
    headers = {"Authorization": header} if header else {}
    assert client.post("/api/v1/predictions", json=BATCH, headers=headers).status_code == 401


def test_predictions_are_stored_read_back_and_replaced_on_repost(client, token):
    assert client.post("/api/v1/predictions", json=BATCH, headers=token).json() == {"stored": 2}
    newer = {**BATCH, "model_version": "2026.11.20-2", "predictions": [{**BATCH["predictions"][0], "point": 4.0, "lo": 3.8, "hi": 4.2}]}
    client.post("/api/v1/predictions", json=newer, headers=token)
    items = client.get("/api/v1/predictions", params={"target": "hrv_ln_rmssd"}).json()["items"]
    assert len(items) == 1 and items[0]["point"] == 4.0 and items[0]["model_version"] == "2026.11.20-2"
    assert items[0]["coverage"] == 0.8
    assert len(client.get("/api/v1/predictions").json()["items"]) == 2


@pytest.mark.parametrize("bad", [
    {"point": 5, "lo": 6, "hi": 7},          # lo above point
    {"target": "Bad Target!"},               # target must be a slug
    {"point": float("nan")},                 # not finite
])
def test_invalid_predictions_are_rejected(client, token, bad):
    item = {**BATCH["predictions"][0], **bad}
    body = {**BATCH, "predictions": [item]}
    import json
    response = client.post("/api/v1/predictions", content=json.dumps(body, allow_nan=True), headers={**token, "Content-Type": "application/json"})
    assert response.status_code == 422
