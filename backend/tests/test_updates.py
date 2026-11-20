import pytest
import requests

from app import config
from app.services import updates

RELEASES = f"{updates.API_BASE}/releases?per_page=100"
TAGS = f"{updates.API_BASE}/repository/tags?per_page=100"
REAL_GET_JSON = updates._get_json  # captured before the autouse fixture swaps in a fake


class FakeGitLab:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def __call__(self, url):
        self.calls.append(url)
        answer = self.responses[url]
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Never touch the network; every test starts with an empty cache on the same clock."""
    clock = {"now": 1000.0}
    monkeypatch.setattr(updates, "_cache", None)
    monkeypatch.setattr(updates, "_now", lambda: clock["now"])
    monkeypatch.setattr(updates, "_get_json", FakeGitLab({}))
    monkeypatch.setattr(config, "APP_VERSION", "0.6.0")
    monkeypatch.delenv("SIGNAL_UPDATE_CHECK", raising=False)
    return clock


def use(monkeypatch, responses):
    fake = FakeGitLab(responses)
    monkeypatch.setattr(updates, "_get_json", fake)
    return fake


def test_versions_compare_numerically():
    assert updates.parse_version("v0.10.0") > updates.parse_version("0.9.9")
    assert updates.parse_version("v1.2.3") == (1, 2, 3)
    assert updates.parse_version("v1.2") is None and updates.parse_version("nightly") is None and updates.parse_version(None) is None


def test_newer_release_is_reported_with_its_notes(client, monkeypatch):
    fake = use(monkeypatch, {RELEASES: [
        {"tag_name": "v0.10.0", "_links": {"self": "https://gitlab.com/x/-/releases/v0.10.0"}},
        {"tag_name": "v0.9.0", "_links": {}},
        {"tag_name": "v1.0.0", "upcoming_release": True},
    ]})
    body = client.get("/api/updates").json()
    assert body["current"] == "0.6.0" and body["latest"] == "0.10.0" and body["available"] is True
    assert body["url"] == "https://gitlab.com/x/-/releases/v0.10.0"
    assert body["error"] is None and body["checked_at"]
    assert fake.calls == [RELEASES]


def test_falls_back_to_version_tags_when_there_are_no_releases(client, monkeypatch):
    use(monkeypatch, {RELEASES: [], TAGS: [{"name": "v0.6.0"}, {"name": "experiment"}, {"name": "v0.5.0"}]})
    body = client.get("/api/updates").json()
    assert body["latest"] == "0.6.0" and body["available"] is False
    assert body["url"] == f"{updates.PROJECT_URL}/-/tags/v0.6.0"


def test_result_is_cached_for_twelve_hours(client, monkeypatch, offline):
    fake = use(monkeypatch, {RELEASES: [{"tag_name": "v0.7.0"}]})
    for _ in range(3):
        assert client.get("/api/updates").json()["available"] is True
    assert len(fake.calls) == 1
    offline["now"] += updates.CACHE_SECONDS + 1
    client.get("/api/updates")
    assert len(fake.calls) == 2


def test_offline_reports_an_error_and_retries_sooner(client, monkeypatch, offline):
    fake = use(monkeypatch, {RELEASES: requests.ConnectionError("no network")})
    response = client.get("/api/updates")
    assert response.status_code == 200
    body = response.json()
    assert body["available"] is False and body["latest"] is None and "GitLab" in body["error"]
    offline["now"] += updates.RETRY_AFTER_ERROR_SECONDS + 1
    fake.responses[RELEASES] = [{"tag_name": "v0.7.0"}]
    assert client.get("/api/updates").json()["available"] is True


def test_unexpected_payload_never_fails_the_request(client, monkeypatch):
    use(monkeypatch, {RELEASES: {"message": "404 Project Not Found"}, TAGS: "nonsense"})
    body = client.get("/api/updates").json()
    assert body["available"] is False and body["error"] is None


def test_preference_turns_the_check_off_without_network(client, monkeypatch):
    fake = use(monkeypatch, {RELEASES: [{"tag_name": "v0.7.0"}]})
    assert client.get("/api/settings").json()["check_updates"] is True
    settings = client.put("/api/preferences", json={"check_updates": False}).json()
    assert settings["check_updates"] is False
    assert client.get("/api/updates").json() == {"current": "0.6.0", "latest": None, "available": False, "url": None, "checked_at": None, "error": None}
    assert fake.calls == []
    client.put("/api/preferences", json={"check_updates": None})
    assert client.get("/api/updates").json()["available"] is True


def test_environment_switch_overrides_the_preference(client, monkeypatch):
    fake = use(monkeypatch, {RELEASES: [{"tag_name": "v0.7.0"}]})
    monkeypatch.setenv("SIGNAL_UPDATE_CHECK", "off")
    client.put("/api/preferences", json={"check_updates": True})
    settings = client.get("/api/settings").json()
    assert settings["check_updates"] is False and settings["locked"]["check_updates"] is True
    assert client.get("/api/updates").json()["available"] is False
    assert fake.calls == []


def test_request_carries_only_a_plain_user_agent(monkeypatch):
    seen = {}

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return []

    def fake_get(url, **kwargs):
        seen.update(url=url, **kwargs)
        return Response()

    monkeypatch.setattr(updates.requests, "get", fake_get)
    REAL_GET_JSON(RELEASES)
    assert seen["headers"] == {"User-Agent": "garmin-signal/0.6.0"}
    assert seen["timeout"] == updates.TIMEOUT_SECONDS
    assert set(seen) == {"url", "headers", "timeout"}
