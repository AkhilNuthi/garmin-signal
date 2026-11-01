from __future__ import annotations

import base64
import json
import os
import time
from datetime import date, timedelta
from typing import Any

import requests


class GarminApiError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class GarminClient:
    """Small read-only client for Garmin's documented Personal API."""

    def __init__(self, api_key: str | None = None, base_url: str | None = None):
        self.api_key = (api_key if api_key is not None else os.getenv("GARMIN_PERSONAL_API_KEY", "")).strip()
        self.base_url = (base_url or os.getenv("GARMIN_API_BASE", "https://personal.connectapi.garmin.com")).rstrip("/")
        self._token: str | None = None
        self._expires_at = 0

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
            raise GarminApiError("Add GARMIN_PERSONAL_API_KEY to backend/.env to connect Garmin.")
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

    def get(self, path: str, params: dict[str, Any] | None = None, retry_auth: bool = True) -> Any:
        token = self.access_token()
        try:
            response = requests.get(
                f"{self.base_url}{path}",
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                params=params,
                timeout=35,
            )
            if response.status_code == 401 and retry_auth:
                self.access_token(force_refresh=True)
                return self.get(path, params=params, retry_auth=False)
            response.raise_for_status()
            if not response.content:
                return None
            return response.json()
        except requests.RequestException as exc:
            raise GarminApiError(_safe_response_error(exc, "Garmin data request failed"), _status_code(exc)) from exc

    def sync(self, start_date: date, end_date: date) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        activities: list[dict[str, Any]] = []
        offset = 0
        page_size = 100
        while True:
            page = self.get(
                "/activitylist-service/activities/search/activities",
                {"start": offset, "limit": page_size, "startDate": start_date.isoformat(), "endDate": end_date.isoformat()},
            )
            rows = _list_payload(page)
            activities.extend(item for item in rows if isinstance(item, dict))
            if len(rows) < page_size:
                break
            offset += page_size
        daily: list[dict[str, Any]] = []
        # Garmin endpoints have different range limits; request bounded chunks.
        cursor = start_date
        while cursor <= end_date:
            chunk_end = min(cursor + timedelta(days=27), end_date)
            from_s, to_s = cursor.isoformat(), chunk_end.isoformat()
            for path, params in (
                ("/sleep-service/sleep/dailySleepSummariesByDate", {"startDate": from_s, "endDate": to_s}),
                (f"/hrv-service/hrv/daily/{from_s}/{to_s}", None),
                ("/usersummary-service/v2/dailysummaries", {"startDate": from_s, "endDate": to_s}),
                ("/wellness-service/wellness/bodyBattery/reports/daily", {"startDate": from_s, "endDate": to_s}),
            ):
                try:
                    result = self.get(path, params)
                except GarminApiError as exc:
                    # A device or account may not provide every wellness metric.
                    if exc.status_code == 404:
                        continue
                    raise
                daily.extend(_list_payload(result))
            cursor = chunk_end + timedelta(days=1)
        return activities, _merge_daily(daily)


def _safe_response_error(exc: requests.RequestException, prefix: str) -> str:
    response = exc.response
    if response is None and isinstance(exc, requests.Timeout):
        return f"{prefix} timed out before Garmin returned a response. Check your connection and try again."
    if response is None and isinstance(exc, requests.ConnectionError):
        return f"{prefix} could not connect to Garmin (DNS, TLS, proxy, or network error). Check internet access and try again."
    code = f" (HTTP {response.status_code})" if response is not None else ""
    if response is not None and response.status_code == 401 and prefix == "Token exchange failed":
        return "Garmin rejected the Personal API key (HTTP 401). Check that the key is complete, active, and created while signed in to the Garmin Connect account you want to sync. Replace it in backend/.env if needed, then restart the API."
    return f"{prefix}{code}. Check Garmin Connect access and try again."


def _status_code(exc: requests.RequestException) -> int | None:
    return exc.response.status_code if exc.response is not None else None


def _list_payload(payload: Any) -> list[Any]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("activities", "dailySleepDTO", "sleepSummaries", "hrvSummaries", "dailySummaries", "bodyBatteryValues", "data", "items"):
            candidate = payload.get(key)
            if isinstance(candidate, list):
                return candidate
        # A daily endpoint may return a single object.
        return [payload]
    return []


def _merge_daily(rows: list[Any]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for item in rows:
        if not isinstance(item, dict):
            continue
        day = item.get("calendarDate") or item.get("date") or item.get("startDate")
        if not day:
            continue
        day = str(day)[:10]
        merged.setdefault(day, {"calendarDate": day}).update(item)
    return list(merged.values())
