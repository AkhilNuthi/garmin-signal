"""Small read-only client for Garmin's documented Personal API."""
from __future__ import annotations

import base64
import json
import time
from collections.abc import Callable, Iterator
from datetime import date, timedelta
from typing import Any

import requests

from . import config, settings_store
from .observability import logger

RETRYABLE_STATUS = {429, 502, 503, 504}
MAX_RETRIES = 3
# Garmin does not document range limits; 28-day windows are accepted by every endpoint we call.
CHUNK_DAYS = 28
TRACK_CHART_SIZE = 1
TRACK_POLYLINE_SIZE = 10000  # Garmin downsamples longer tracks to this many points


class GarminApiError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def iter_chunks(start: date, end: date, days: int = CHUNK_DAYS) -> Iterator[tuple[date, date]]:
    """Inclusive, gap-free windows of at most ``days`` days covering ``start..end``."""
    cursor = start
    while cursor <= end:
        chunk_end = min(cursor + timedelta(days=days - 1), end)
        yield cursor, chunk_end
        cursor = chunk_end + timedelta(days=1)


class GarminClient:
    def __init__(self, api_key: str | None = None, base_url: str | None = None, sleep: Callable[[float], None] = time.sleep):
        self.api_key = (api_key if api_key is not None else settings_store.garmin_api_key()).strip()
        self.base_url = (base_url or config.garmin_api_base()).rstrip("/")
        self._token: str | None = None
        self._expires_at = 0
        self._sleep = sleep

    # --- auth & transport ---------------------------------------------------------------------

    @staticmethod
    def _jwt_exp(token: str) -> int:
        try:
            payload = token.split(".")[1]
            payload += "=" * (-len(payload) % 4)
            return int(json.loads(base64.urlsafe_b64decode(payload)).get("exp", 0))
        except (IndexError, ValueError, TypeError, json.JSONDecodeError):
            return 0

    def access_token(self, force_refresh: bool = False) -> str:
        if not self.api_key:
            raise GarminApiError("Connect your Garmin account in Settings first.")
        if not force_refresh and self._token and self._expires_at > time.time() + 1800:
            return self._token
        try:
            response = requests.post(
                f"{self.base_url}/personalapitoken-service/personal-api/personal-api-key/token",
                headers={"Accept": "*/*", "Authorization": f"ApiKey {self.api_key}"},
                timeout=25,
            )
            response.raise_for_status()
            # Garmin's official Personal API client consumes this endpoint as plain text.
            # Accept JSON too for compatibility with proxies that wrap the JWT.
            token = response.text.strip()
            if token.startswith("{"):
                payload = json.loads(token)
                token = payload.get("access_token") or payload.get("token") or ""
            if not token:
                raise GarminApiError("Garmin token response did not include an access token.")
            self._token = token
            self._expires_at = self._jwt_exp(token) or int(time.time()) + 23 * 3600
            return token
        except requests.RequestException as exc:
            raise GarminApiError(_safe_response_error(exc, "Token exchange failed"), _status_code(exc)) from exc

    def _send(self, path: str, params: dict[str, Any] | None, accept: str, retry_auth: bool = True) -> requests.Response:
        """GET with one token refresh on 401 and backoff on retryable statuses; never raises on HTTP status."""
        token = self.access_token()
        attempt = 0
        while True:
            try:
                response = requests.get(
                    f"{self.base_url}{path}",
                    headers={"Authorization": f"Bearer {token}", "Accept": accept},
                    params=params,
                    timeout=35,
                )
            except requests.RequestException as exc:
                raise GarminApiError(_safe_response_error(exc, "Garmin data request failed"), _status_code(exc)) from exc
            if response.status_code == 401 and retry_auth:
                self.access_token(force_refresh=True)
                return self._send(path, params, accept, retry_auth=False)
            if response.status_code in RETRYABLE_STATUS and attempt < MAX_RETRIES:
                attempt += 1
                self._sleep(_retry_delay(response, attempt))
                continue
            return response

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        response = self._send(path, params, "application/json")
        try:
            response.raise_for_status()
            if not response.content:
                return None
            return response.json()
        except requests.RequestException as exc:
            raise GarminApiError(_safe_response_error(exc, "Garmin data request failed"), _status_code(exc)) from exc

    def get_raw(self, path: str, params: dict[str, Any] | None = None, accept: str = "*/*") -> tuple[int, str, bytes]:
        """Status, content type and body without raising on HTTP errors (for probing endpoints)."""
        response = self._send(path, params, accept)
        return response.status_code, response.headers.get("Content-Type", ""), response.content or b""

    # --- endpoints ----------------------------------------------------------------------------

    def activities(self, start: date, end: date, page_size: int = 100) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        offset = 0
        while True:
            page = _list_payload(self.get(
                "/activitylist-service/activities/search/activities",
                {"start": offset, "limit": page_size, "startDate": start.isoformat(), "endDate": end.isoformat()},
            ))
            rows.extend(item for item in page if isinstance(item, dict))
            if len(page) < page_size:
                return rows
            offset += page_size

    def sleep_summaries(self, start: date, end: date) -> list[Any]:
        return _list_payload(self.get("/sleep-service/sleep/dailySleepSummariesByDate", _range(start, end)))

    def hrv_summaries(self, start: date, end: date) -> list[Any]:
        return _list_payload(self.get(f"/hrv-service/hrv/daily/{start.isoformat()}/{end.isoformat()}"))

    def daily_summaries(self, start: date, end: date) -> list[Any]:
        return _list_payload(self.get("/usersummary-service/v2/dailysummaries", _range(start, end)))

    def body_battery(self, start: date, end: date) -> list[Any]:
        return _list_payload(self.get("/wellness-service/wellness/bodyBattery/reports/daily", _range(start, end)))

    def vo2max(self, start: date, end: date) -> list[Any]:
        return _list_payload(self.get(f"/metrics-service/metrics/maxmet/daily/{start.isoformat()}/{end.isoformat()}"))

    def daily_steps(self, start: date, end: date) -> list[Any]:
        return _list_payload(self.get(f"/usersummary-service/stats/steps/daily/{start.isoformat()}/{end.isoformat()}"))

    def activity_details(self, activity_id: str) -> Any:
        """Per-activity details; ``geoPolylineDTO.polyline`` holds the GPS track (small chart size: only the track is used)."""
        return self.get(f"/activity-service/activity/{activity_id}/details",
                        {"maxChartSize": TRACK_CHART_SIZE, "maxPolylineSize": TRACK_POLYLINE_SIZE})

    def wellness_sources(self) -> dict[str, Callable[[date, date], list[Any]]]:
        """Daily wellness endpoints keyed by the raw-JSON namespace they are stored under."""
        return {
            "summary": self.daily_summaries,
            "sleep": self.sleep_summaries,
            "hrv": self.hrv_summaries,
            "body_battery": self.body_battery,
        }


def _range(start: date, end: date) -> dict[str, str]:
    return {"startDate": start.isoformat(), "endDate": end.isoformat()}


def _retry_delay(response: Any, attempt: int) -> float:
    headers = getattr(response, "headers", None) or {}
    try:
        retry_after = headers.get("Retry-After")
        return min(30.0, max(0.0, float(retry_after)))
    except (AttributeError, TypeError, ValueError):
        return float(2 ** (attempt - 1))


def _safe_response_error(exc: requests.RequestException, prefix: str) -> str:
    response = exc.response
    if response is None and isinstance(exc, requests.Timeout):
        return f"{prefix} timed out before Garmin returned a response. Check your connection and try again."
    if response is None and isinstance(exc, requests.ConnectionError):
        return f"{prefix} could not connect to Garmin (DNS, TLS, proxy, or network error). Check internet access and try again."
    code = f" (HTTP {response.status_code})" if response is not None else ""
    if response is not None and response.status_code == 401 and prefix == "Token exchange failed":
        return "Garmin rejected the Personal API key (HTTP 401). Check that the key is complete, active, and created while signed in to the Garmin Connect account you want to sync. Create a new key in Garmin Connect and enter it again in Settings."
    if response is not None and response.status_code == 400 and prefix == "Token exchange failed":
        return ("Garmin refused the Personal API key (HTTP 400): it is usually expired, revoked, or pasted incompletely "
                "(missing characters, extra spaces or quotes). Create a new key in Garmin Connect and enter it again. "
                "If GARMIN_PERSONAL_API_KEY is set in backend/.env, that value wins over Settings: update it there and restart Signal.")
    if response is not None and response.status_code == 429:
        return f"{prefix}{code}: Garmin is rate limiting requests. Wait a few minutes and try again."
    return f"{prefix}{code}. Check Garmin Connect access and try again."


def _status_code(exc: requests.RequestException) -> int | None:
    return exc.response.status_code if exc.response is not None else None


_LIST_KEYS = ("activities", "dailySleepDTO", "sleepSummaries", "hrvSummaries", "dailySummaries",
              "bodyBatteryValues", "values", "data", "items")


def _list_payload(payload: Any) -> list[Any]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in _LIST_KEYS:
            candidate = payload.get(key)
            if isinstance(candidate, list):
                return candidate
        if not payload:
            return []
        # A daily endpoint may return a single object; log its shape (keys only) for diagnostics.
        logger.debug("single-object Garmin payload", extra={"payload_keys": sorted(payload)[:20]})
        return [payload]
    return []
