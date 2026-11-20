"""Optional local password: sessions, the /api guard, its exemptions, recovery and login backoff."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app import auth, settings_store

PASSWORD = "correct horse"
LOCKED = {"detail": "Sign in to continue."}


@pytest.fixture(autouse=True)
def fresh_throttle(monkeypatch):
    auth.throttle.reset()
    monkeypatch.delenv("SIGNAL_RESET_PASSWORD", raising=False)
    monkeypatch.delenv("ML_INGEST_TOKEN", raising=False)
    yield
    auth.throttle.reset()


def stranger() -> TestClient:
    """A second browser with no cookies (lifespan already ran in ``client``)."""
    from app.main import app

    return TestClient(app)


def enable(client, password=PASSWORD):
    response = client.put("/api/auth/password", json={"new_password": password})
    assert response.status_code == 200, response.text
    return response


def test_off_by_default(client):
    assert client.get("/api/auth/status").json() == {"enabled": False, "authenticated": True}
    assert client.get("/api/settings").status_code == 200


def test_enabling_locks_other_browsers_but_keeps_the_owner_signed_in(client):
    assert client.put("/api/auth/password", json={"new_password": "short"}).status_code == 422
    response = enable(client)
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "max-age=2592000" in cookie and "secure" not in cookie
    assert settings_store.password_hash().startswith("scrypt$")
    assert PASSWORD not in settings_store.password_hash()
    assert client.get("/api/settings").status_code == 200

    other = stranger()
    blocked = other.get("/api/settings")
    assert blocked.status_code == 401 and blocked.json() == LOCKED
    assert other.get("/api/today").status_code == 401
    assert other.get("/api/health").status_code == 200
    assert other.get("/api/auth/status").json() == {"enabled": True, "authenticated": False}


def test_login_and_logout(client):
    enable(client)
    other = stranger()
    wrong = other.post("/api/auth/login", json={"password": "not it at all"})
    assert wrong.status_code == 401 and "isn't right" in wrong.json()["detail"]
    assert other.get("/api/settings").status_code == 401

    assert other.post("/api/auth/login", json={"password": PASSWORD}).json() == {"enabled": True, "authenticated": True}
    assert other.get("/api/settings").status_code == 200
    assert other.get("/api/auth/status").json()["authenticated"] is True

    assert other.post("/api/auth/logout").status_code == 200
    assert other.get("/api/settings").status_code == 401


def test_login_without_a_password_is_a_conflict(client):
    assert client.post("/api/auth/login", json={"password": "anything"}).status_code == 409


def test_changing_the_password_signs_out_old_sessions(client):
    enable(client)
    other = stranger()
    other.post("/api/auth/login", json={"password": PASSWORD})
    assert other.get("/api/settings").status_code == 200

    assert client.put("/api/auth/password", json={"new_password": "brand new pass"}).status_code == 403
    assert client.put("/api/auth/password", json={"current_password": "nope nope", "new_password": "brand new pass"}).status_code == 403
    changed = client.put("/api/auth/password", json={"current_password": PASSWORD, "new_password": "brand new pass"})
    assert changed.status_code == 200
    assert client.get("/api/settings").status_code == 200  # the browser that changed it gets a fresh session
    assert other.get("/api/settings").status_code == 401
    assert other.post("/api/auth/login", json={"password": PASSWORD}).status_code == 401
    assert other.post("/api/auth/login", json={"password": "brand new pass"}).status_code == 200


def test_turning_the_password_off(client):
    enable(client)
    assert client.request("DELETE", "/api/auth/password", json={"current_password": "wrong one"}).status_code == 403
    assert client.request("DELETE", "/api/auth/password", json={"current_password": PASSWORD}).json() == {"enabled": False, "authenticated": True}
    assert settings_store.password_hash() == ""
    assert stranger().get("/api/settings").status_code == 200


def test_ml_bearer_opens_only_the_v1_api(client, monkeypatch):
    monkeypatch.setenv("ML_INGEST_TOKEN", "ml-secret-token")
    enable(client)
    worker = stranger()
    bearer = {"Authorization": "Bearer ml-secret-token"}
    assert worker.get("/api/v1/predictions", headers=bearer).status_code == 200
    assert worker.get("/api/v1/export/daily", headers=bearer).status_code == 200
    assert worker.get("/api/settings", headers=bearer).status_code == 401
    assert worker.get("/api/today", headers=bearer).status_code == 401
    assert worker.get("/api/v1/predictions", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert worker.get("/api/v1/predictions").status_code == 401


def test_empty_ml_token_never_matches(client):
    enable(client)
    assert stranger().get("/api/v1/predictions", headers={"Authorization": "Bearer "}).status_code == 401


def test_reset_env_var_clears_the_password(client, monkeypatch):
    from app.main import app

    enable(client)
    monkeypatch.setenv("SIGNAL_RESET_PASSWORD", "1")
    with TestClient(app) as restarted:  # startup runs the reset
        assert restarted.get("/api/auth/status").json() == {"enabled": False, "authenticated": True}
        assert restarted.get("/api/settings").status_code == 200


def test_login_backoff(client, monkeypatch):
    enable(client)
    other = stranger()
    now = [time.monotonic()]
    monkeypatch.setattr(auth, "_clock", lambda: now[0])
    for _ in range(auth.LoginThrottle.FREE_ATTEMPTS):
        assert other.post("/api/auth/login", json={"password": "guessing"}).status_code == 401
    locked = other.post("/api/auth/login", json={"password": PASSWORD})  # even the right one waits
    assert locked.status_code == 429
    assert locked.headers["Retry-After"] == "30"
    assert "Try again in 30 seconds" in locked.json()["detail"]

    now[0] += 31
    assert other.post("/api/auth/login", json={"password": "guessing"}).status_code == 401
    assert other.post("/api/auth/login", json={"password": PASSWORD}).headers["Retry-After"] == "60"  # doubled

    now[0] += 61
    assert other.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200
    assert auth.throttle.failures == 0


def test_session_tokens_expire_and_resist_tampering(client):
    enable(client)
    stored = settings_store.password_hash()
    token = auth.new_session(stored)
    assert auth.session_valid(token, stored)
    expires, _, signature = token.partition(".")
    assert not auth.session_valid(f"{int(expires) + 1}.{signature}", stored)
    past = int(time.time()) - 1
    assert not auth.session_valid(f"{past}.{auth._signature(past, stored)}", stored)
    assert not auth.session_valid("garbage", stored)
    assert not auth.session_valid(None, stored)


def test_password_hashes_are_salted():
    first, second = auth.hash_password(PASSWORD), auth.hash_password(PASSWORD)
    assert first != second
    assert auth.verify_password(PASSWORD, first) and not auth.verify_password("other", first)
    assert not auth.verify_password(PASSWORD, "not-a-hash")
