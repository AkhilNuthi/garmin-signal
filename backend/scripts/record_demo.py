"""Record the synthetic demo athlete's API responses as static JSON for the GitLab Pages demo.

Runs the app in-process in demo-only mode against an empty temporary database, so only made-up data
can be served. Output: frontend/public/demo-data/<key>.json (key scheme matches frontend/src/api/demo.js).

    python backend/scripts/record_demo.py
"""
from __future__ import annotations

import calendar
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "frontend" / "public" / "demo-data"
TMP = Path(tempfile.mkdtemp(prefix="signal-demo-"))

# Isolate from any real install: fresh DB, no keys, no outbound update check.
os.environ.update({
    "SIGNAL_DEMO_ONLY": "1", "GARMIN_SIGNAL_DB": str(TMP / "demo.sqlite3"), "GARMIN_PERSONAL_API_KEY": "",
    "ML_INGEST_TOKEN": "", "SIGNAL_UPDATE_CHECK": "off", "SYNC_DAILY_AT": "", "ANTHROPIC_API_KEY": "",
})
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import create_app  # noqa: E402


def key(path: str, params: dict) -> str:
    """Must match demoKey() in frontend/src/api/demo.js."""
    name = path.removeprefix("/api/").replace("/", "__")
    query = urlencode(sorted((k, str(v)) for k, v in params.items() if k != "mode" and v not in (None, "")))
    return re.sub(r"[^A-Za-z0-9_.-]", "-", f"{name}_{query}" if query else name)


def main() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True, exist_ok=True)
    with TestClient(create_app()) as client:
        def get(path: str, **params):
            response = client.get(path, params={"mode": "demo", **params})
            if response.status_code != 200:
                print(f"skip {path} {params}: {response.status_code}")
                return None
            data = response.json()
            (OUT / f"{key(path, params)}.json").write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
            return data

        for path in ("/api/auth/status", "/api/settings", "/api/today", "/api/journey", "/api/home", "/api/achievements",
                     "/api/results", "/api/explorer", "/api/explorer/tiles", "/api/explorer/privacy-zones", "/api/explorer/heatmap",
                     "/api/explorer/records", "/api/updates", "/api/llm/status"):
            get(path)
        get("/api/reports/weekly", limit=8)
        for metric in ("minutes", "load", "steps"):
            get("/api/journal/heatmap", metric=metric, days=365)
        for days in (14, 30, 90):
            get("/api/recovery", days=days)
        sports: set[str] = set()
        for days in (30, 90, 365):
            training = get("/api/training", days=days) or {}
            sports |= {s["sport"] for s in training.get("sports", [])}
            get("/api/weather/activities", days=days)
        for days in (30, 90, 365):
            for sport in sports:
                get("/api/training", days=days, sport=sport)
        for sport in sports:
            get("/api/explorer/heatmap", sport=sport)

        # Explorer year/month filter: every period with a route (since/until as ExplorerPage sends them).
        record_ids = {r["activity_id"] for r in get("/api/explorer/records") or []}
        months = sorted({line["date"][:7] for line in (get("/api/explorer/heatmap") or {}).get("lines", [])})
        periods = [(f"{y}-01-01", f"{y}-12-31") for y in sorted({m[:4] for m in months})]
        periods += [(f"{m}-01", f"{m}-{calendar.monthrange(int(m[:4]), int(m[5:]))[1]:02d}") for m in months]
        for since, until in periods:
            get("/api/explorer/tiles", since=since, until=until)
            for sport in (None, *sports):
                get("/api/explorer/heatmap", sport=sport, since=since, until=until)
            record_ids |= {r["activity_id"] for r in get("/api/explorer/records", since=since, until=until) or []}

        # Journal: the last 13 months plus each day that has something on it.
        today = (get("/api/settings") or {}).get("today") or __import__("datetime").date.today().isoformat()
        year, month = int(today[:4]), int(today[5:7])
        # Unparameterised copy: the fallback when the viewer's calendar has moved past the recording.
        (OUT / "journal.json").write_text(json.dumps(client.get("/api/journal", params={"mode": "demo", "month": today[:7]}).json()), encoding="utf-8")
        for _ in range(13):
            data = get("/api/journal", month=f"{year:04d}-{month:02d}") or {}
            for day in data.get("days", []):
                if isinstance(day, dict) and day.get("date"):
                    get(f"/api/journal/{day['date']}")
            year, month = (year, month - 1) if month > 1 else (year - 1, 12)

        # Activity log pages, and the tracks of recent activities the Explorer can open.
        ids: set[str] = set()
        for days in (30, 90, 365):
            for sport in (None, *sports):  # every page of the Training activity log (15 per page)
                offset, total = 0, 1
                while offset < total:
                    page = get("/api/activities", days=days, sport=sport, limit=15, offset=offset) or {}
                    total = page.get("total", 0)
                    if offset == 0:
                        ids |= {a["activity_id"] for a in page.get("items", []) if a.get("has_track")}
                    offset += 15
        ids |= {a["activity_id"] for a in (get("/api/explorer") or {}).get("recent", [])}
        ids |= record_ids
        for activity_id in sorted(ids):
            get(f"/api/activities/{activity_id}/track")

    shutil.rmtree(TMP, ignore_errors=True)
    print(f"wrote {len(list(OUT.glob('*.json')))} files to {OUT}")


if __name__ == "__main__":
    main()
