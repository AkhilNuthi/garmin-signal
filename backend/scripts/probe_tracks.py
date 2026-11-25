"""Probe which Garmin Personal API endpoints serve full GPS tracks for one activity.

Prints only status, content type, size and payload *shape* (key names, list lengths, file names) —
never coordinate values or the token.

Usage (from backend/):  python scripts/probe_tracks.py [activity_id]
Without an id, the newest synced activity with a start position is used.
"""
from __future__ import annotations

import io
import json
import sys
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import connection  # noqa: E402
from app.garmin import GarminApiError, GarminClient  # noqa: E402

ENDPOINTS = [
    ("details", "/activity-service/activity/{id}/details", {"maxChartSize": 2000, "maxPolylineSize": 4000}, "application/json"),
    ("polyline", "/activity-service/activity/{id}/polyline/full-resolution/", None, "application/json"),
    ("fit", "/download-service/files/activity/{id}", None, "*/*"),
    ("gpx", "/download-service/export/gpx/activity/{id}", None, "application/gpx+xml, */*"),
]


def pick_activity() -> tuple[str, str]:
    with connection() as db:
        row = db.execute(
            "SELECT activity_id, sport FROM activities "
            "WHERE json_extract(raw_json, '$.startLatitude') IS NOT NULL ORDER BY start_date DESC LIMIT 1"
        ).fetchone()
    if not row:
        sys.exit("No synced activity with a start position; sync first or pass an activity id.")
    return row["activity_id"], row["sport"]


def shape(value, depth: int = 0) -> str:
    """Key names and list lengths only, never values."""
    if isinstance(value, dict):
        if depth >= 2:
            return f"{{{len(value)} keys}}"
        return "{" + ", ".join(f"{k}: {shape(v, depth + 1)}" for k, v in sorted(value.items())) + "}"
    if isinstance(value, list):
        inner = f" of {shape(value[0], depth + 1)}" if value and isinstance(value[0], (dict, list)) else ""
        return f"[{len(value)}{inner}]"
    return type(value).__name__


def describe(content_type: str, body: bytes) -> str:
    if not body:
        return "empty body"
    if body[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            return "zip: " + ", ".join(f"{Path(i.filename).suffix or i.filename} ({i.file_size} B)" for i in archive.infolist())
    if b"<gpx" in body[:2000]:
        return f"gpx: {body.count(b'<trkpt')} trkpt, {body.count(b'<trkseg')} trkseg, DOCTYPE={b'<!DOCTYPE' in body}"
    if "json" in content_type or body[:1] in (b"{", b"["):
        try:
            return "json: " + shape(json.loads(body))
        except ValueError:
            return "unparseable json"
    return f"other ({body[:4]!r} prefix)"


def main() -> None:
    activity_id, sport = (sys.argv[1], "?") if len(sys.argv) > 1 else pick_activity()
    print(f"Probing one {sport} activity")
    client = GarminClient()
    for index, (name, path, params, accept) in enumerate(ENDPOINTS):
        if index:
            time.sleep(1)
        try:
            status, content_type, body = client.get_raw(path.format(id=activity_id), params, accept)
        except GarminApiError as exc:
            print(f"{name:9} error: {exc}")
            continue
        detail = describe(content_type, body) if status == 200 else ""
        print(f"{name:9} HTTP {status}  {content_type or '-'}  {len(body)} B  {detail}")


if __name__ == "__main__":
    main()
