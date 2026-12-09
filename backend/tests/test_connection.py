"""Connecting Garmin from the app: the key is checked, stored locally and never returned."""
import pytest

from app.api import routes_system
from app.garmin import GarminApiError


class FakeClient:
    def __init__(self, error=None):
        self.error = error

    def access_token(self, force_refresh=False):
        if self.error:
            raise self.error
        return "token"


def use(monkeypatch, client):
    monkeypatch.setattr(routes_system, "_client", lambda key: client)


def test_valid_key_is_saved_and_never_echoed(client, monkeypatch):
    use(monkeypatch, FakeClient())
    response = client.put("/api/connection", json={"api_key": "  abcdefgh-1234  "})
    assert response.status_code == 200
    data = response.json()
    assert data["live_configured"] is True and data["key_source"] == "app"
    assert "abcdefgh" not in response.text and "abcdefgh" not in client.get("/api/settings").text

    from app import settings_store
    assert settings_store.garmin_api_key() == "abcdefgh-1234"


@pytest.mark.parametrize("status,expected", [(401, 400), (503, 502), (None, 502)])
def test_rejected_or_unreachable_key_is_not_saved(client, monkeypatch, status, expected):
    use(monkeypatch, FakeClient(GarminApiError("nope", status)))
    assert client.put("/api/connection", json={"api_key": "abcdefgh"}).status_code == expected
    assert client.get("/api/settings").json()["live_configured"] is False


def test_disconnect_forgets_the_key(client, monkeypatch):
    use(monkeypatch, FakeClient())
    client.put("/api/connection", json={"api_key": "abcdefgh"})
    assert client.delete("/api/connection").json()["key_source"] is None


def test_app_key_overrides_the_environment_key(client, monkeypatch):
    monkeypatch.setenv("GARMIN_PERSONAL_API_KEY", "from-env")
    data = client.get("/api/settings").json()
    assert data["key_source"] == "env" and data["locked"]["garmin_key"] is False
    use(monkeypatch, FakeClient())
    assert client.put("/api/connection", json={"api_key": "abcdefgh"}).json()["key_source"] == "app"
    assert client.delete("/api/connection").json()["key_source"] == "env"


def test_sync_time_and_timezone_are_validated_and_saved(client, monkeypatch):
    monkeypatch.delenv("SYNC_DAILY_AT", raising=False)
    data = client.put("/api/preferences", json={"sync_daily_at": "21:30", "timezone": "Asia/Kolkata"}).json()
    assert data["sync_daily_at"] == "21:30" and data["timezone"] == "Asia/Kolkata"
    assert client.put("/api/preferences", json={"sync_daily_at": "9pm"}).status_code == 422
    assert client.put("/api/preferences", json={"timezone": "Mars/Base"}).status_code == 422
