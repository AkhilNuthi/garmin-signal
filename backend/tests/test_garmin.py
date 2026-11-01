import base64
import json
import time

import requests

from app.garmin import GarminClient


def jwt_with_exp(exp):
    body = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).decode().rstrip("=")
    return f"header.{body}.signature"


def test_token_is_cached_until_near_expiry(monkeypatch):
    client = GarminClient(api_key="secret", base_url="https://example.test")
    client._token = "cached"
    client._expires_at = int(time.time()) + 5000
    assert client.access_token() == "cached"


def test_token_expiry_is_read_from_jwt():
    expiry = int(time.time()) + 3600
    assert GarminClient._jwt_exp(jwt_with_exp(expiry)) == expiry


def test_missing_key_fails_before_network():
    client = GarminClient(api_key="", base_url="https://example.test")
    try:
        client.access_token()
    except Exception as exc:
        assert "GARMIN_PERSONAL_API_KEY" in str(exc)
    else:
        raise AssertionError("Expected an error when no Personal API key is set")


def test_rejected_personal_key_error_is_actionable_and_redacted(monkeypatch):
    from app.garmin import GarminApiError

    response = requests.Response()
    response.status_code = 401
    response._content = b"do not expose upstream response"
    monkeypatch.setattr("app.garmin.requests.post", lambda *args, **kwargs: response)
    try:
        GarminClient(api_key="test-key").access_token()
    except GarminApiError as exc:
        assert "rejected the Personal API key" in str(exc)
        assert "do not expose" not in str(exc)
    else:
        raise AssertionError("Expected an invalid Personal API key to fail")


def test_token_exchange_connection_error_is_specific_and_redacted(monkeypatch):
    from app.garmin import GarminApiError

    def fail(*args, **kwargs):
        raise requests.ConnectionError("sensitive transport details")

    monkeypatch.setattr("app.garmin.requests.post", fail)
    try:
        GarminClient(api_key="test-key").access_token()
    except GarminApiError as exc:
        assert "could not connect to Garmin" in str(exc)
        assert "DNS, TLS, proxy, or network" in str(exc)
        assert "sensitive transport details" not in str(exc)
    else:
        raise AssertionError("Expected a connection failure to be wrapped")


def test_expired_access_token_is_refreshed_once(monkeypatch):
    class Response:
        def __init__(self, status_code, payload=None):
            self.status_code = status_code
            self._payload = payload or {}
            self.content = json.dumps(self._payload).encode()
            self.text = self.content.decode()

        def json(self):
            return self._payload

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.HTTPError(response=self)

    auth_calls = []
    data_calls = []

    def post(*args, **kwargs):
        auth_calls.append(1)
        return Response(200, {"access_token": jwt_with_exp(int(time.time()) + 86000)})

    def get(*args, **kwargs):
        data_calls.append(1)
        return Response(401 if len(data_calls) == 1 else 200, {"ok": True})

    monkeypatch.setattr("app.garmin.requests.post", post)
    monkeypatch.setattr("app.garmin.requests.get", get)
    client = GarminClient(api_key="secret", base_url="https://example.test")

    assert client.get("/example") == {"ok": True}
    assert len(auth_calls) == 2
    assert len(data_calls) == 2


def test_token_endpoint_plain_text_jwt_response(monkeypatch):
    token = jwt_with_exp(int(time.time()) + 86000)

    class Response:
        status_code = 200
        text = f" {token}\n"

        def raise_for_status(self):
            pass

    def post(url, headers, timeout):
        assert url.endswith("/personalapitoken-service/personal-api/personal-api-key/token")
        assert headers["Authorization"] == "ApiKey test-key"
        assert headers["Accept"] == "*/*"
        return Response()

    monkeypatch.setattr("app.garmin.requests.post", post)
    client = GarminClient(api_key="test-key", base_url="https://example.test")
    assert client.access_token() == token
