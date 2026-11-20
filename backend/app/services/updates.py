"""Ask GitLab, where Signal is published, whether a newer version exists.

Only a plain GET with ``User-Agent: garmin-signal/<version>`` is sent: no identifiers, no data.
The answer is cached in memory; failures never raise, they come back as ``error``.
"""
from __future__ import annotations

import re
import threading
import time
from datetime import UTC, datetime
from typing import Any

import requests

from .. import config
from ..observability import logger

API_BASE = "https://gitlab.com/api/v4/projects/nuthi.bng43%2Fgarmin_dashboard"
PROJECT_URL = "https://gitlab.com/nuthi.bng43/garmin_dashboard"
TIMEOUT_SECONDS = 5
CACHE_SECONDS = 12 * 3600
RETRY_AFTER_ERROR_SECONDS = 15 * 60  # an offline start should not hide updates for half a day
VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")

_now = time.monotonic  # module attributes so tests can substitute them
_cache_lock = threading.Lock()
_cache: tuple[float, dict[str, Any]] | None = None


def parse_version(text: Any) -> tuple[int, int, int] | None:
    match = VERSION.match(text.strip()) if isinstance(text, str) else None
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


def _get_json(url: str) -> Any:
    response = requests.get(url, headers={"User-Agent": f"garmin-signal/{config.APP_VERSION}"}, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.json()


def _latest() -> tuple[str, str] | None:
    """(tag, release notes URL) of the newest published release, else of the newest ``vX.Y.Z`` tag."""
    releases = [(version, r["tag_name"], (r.get("_links") or {}).get("self") or f"{PROJECT_URL}/-/releases/{r['tag_name']}")
                for r in _get_json(f"{API_BASE}/releases?per_page=100")
                if isinstance(r, dict) and not r.get("upcoming_release") and (version := parse_version(r.get("tag_name")))]
    if not releases:
        releases = [(version, t["name"], f"{PROJECT_URL}/-/tags/{t['name']}")
                    for t in _get_json(f"{API_BASE}/repository/tags?per_page=100")
                    if isinstance(t, dict) and (version := parse_version(t.get("name")))]
    if not releases:
        return None
    _, tag, url = max(releases, key=lambda release: release[0])
    return tag, url


def _fetch() -> tuple[float, dict[str, Any]]:
    checked_at = datetime.now(UTC).isoformat(timespec="seconds")
    try:
        latest = _latest()
    except Exception as exc:  # network, HTTP or unexpected JSON: report it, never fail the request
        logger.warning("update check failed", extra={"error_type": type(exc).__name__})
        return RETRY_AFTER_ERROR_SECONDS, {"latest": None, "url": None, "checked_at": checked_at,
                                           "error": "Couldn't reach GitLab to check for updates."}
    tag, url = latest or (None, None)
    return CACHE_SECONDS, {"latest": tag.lstrip("v") if tag else None, "url": url, "checked_at": checked_at, "error": None}


def check(*, enabled: bool) -> dict[str, Any]:
    current = config.APP_VERSION
    if not enabled:
        return {"current": current, "latest": None, "available": False, "url": None, "checked_at": None, "error": None}
    global _cache
    with _cache_lock:
        if _cache is None or _now() >= _cache[0]:
            ttl, result = _fetch()
            _cache = (_now() + ttl, result)
        result = _cache[1]
    latest, mine = parse_version(result["latest"]), parse_version(current)
    return {"current": current, **result, "available": bool(latest and mine and latest > mine)}
