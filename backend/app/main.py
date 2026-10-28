from __future__ import annotations

import json
import os
import time
import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .analytics import dashboard_summary, normalize_activity, normalize_metric
from .database import connection, init_db, json_load
from .demo import synthetic_data
from .garmin import GarminApiError, GarminClient
from .observability import configure_logging, logger, recent_logs

configure_logging()
load_dotenv()
init_db()
app = FastAPI(title="Garmin Signal API", version="0.1.0", description="Private Garmin analytics and transparent running projections")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type"],
    expose_headers=["X-Request-ID"],
)


@app.middleware("http")
async def request_diagnostics(request: Request, call_next):
    request_id = uuid.uuid4().hex[:12]
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception as exc:
        route = getattr(request.scope.get("route"), "path", "/unmatched")
        logger.error("request failed", extra={"request_id": request_id, "method": request.method, "route": route, "status_code": 500, "duration_ms": round((time.perf_counter() - started) * 1000, 2), "error_type": type(exc).__name__})
        raise
    route = getattr(request.scope.get("route"), "path", "/unmatched")
    duration_ms = round((time.perf_counter() - started) * 1000, 2)
    response.headers["X-Request-ID"] = request_id
    logger.info("request complete", extra={"request_id": request_id, "method": request.method, "route": route, "status_code": response.status_code, "duration_ms": duration_ms})
    return response


class SyncRequest(BaseModel):
    days: int = Field(default=90, ge=7, le=730)


class NoteRequest(BaseModel):
    rpe: int = Field(ge=1, le=10)
    note: str = Field(default="", max_length=500)


class ResultRequest(BaseModel):
    event_date: date
    distance_meters: float = Field(gt=0)
    time_seconds: float = Field(gt=0)
    label: str = Field(default="Race or time trial", max_length=80)


class PreferenceRequest(BaseModel):
    garmin_10k_minutes: float | None = Field(default=None, gt=0, le=600)


def _db_activities() -> list[dict[str, Any]]:
    with connection() as db:
        rows = db.execute("SELECT * FROM activities ORDER BY start_date DESC").fetchall()
    return [dict(row) | {"raw": json_load(row["raw_json"], {})} for row in rows]


def _db_metrics() -> list[dict[str, Any]]:
    with connection() as db:
        rows = db.execute("SELECT * FROM daily_metrics ORDER BY metric_date DESC").fetchall()
    return [dict(row) | {"raw": json_load(row["raw_json"], {})} for row in rows]


def _db_results() -> list[dict[str, Any]]:
    with connection() as db:
        return [dict(row) for row in db.execute("SELECT * FROM race_results ORDER BY event_date DESC").fetchall()]


def _preference() -> float | None:
    with connection() as db:
        row = db.execute("SELECT value_json FROM preferences WHERE preference_key='garmin_10k_minutes'").fetchone()
    return json_load(row[0]) if row else None


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "garmin-signal"}


@app.get("/api/settings")
def settings() -> dict[str, Any]:
    return {"live_configured": bool(os.getenv("GARMIN_PERSONAL_API_KEY", "").strip()), "garmin_10k_minutes": _preference()}


@app.get("/api/logs")
def app_logs(limit: int = Query(default=100, ge=1, le=200), level: str | None = Query(default=None, pattern="^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$")) -> dict[str, Any]:
    return {"entries": recent_logs(limit=limit, level=level)}


@app.put("/api/preferences")
def save_preferences(payload: PreferenceRequest) -> dict[str, Any]:
    with connection() as db:
        if payload.garmin_10k_minutes is None:
            db.execute("DELETE FROM preferences WHERE preference_key='garmin_10k_minutes'")
        else:
            db.execute("INSERT INTO preferences(preference_key,value_json) VALUES('garmin_10k_minutes',?) ON CONFLICT(preference_key) DO UPDATE SET value_json=excluded.value_json", (json.dumps(payload.garmin_10k_minutes),))
    return settings()


@app.get("/api/dashboard")
def dashboard(mode: str = Query(default="demo", pattern="^(demo|live)$"), days: int = Query(default=90, ge=7, le=730), sport: str | None = None) -> dict[str, Any]:
    if mode == "demo":
        activities, metrics, results, garmin = synthetic_data()
    else:
        activities, metrics, results, garmin = _db_activities(), _db_metrics(), _db_results(), _preference()
        # Empty live accounts still get a useful dashboard and can diagnose connection issues.
    summary = dashboard_summary(activities, metrics, results, days, garmin)
    if sport:
        key = sport.lower()
        activities = [a for a in activities if a["sport"].lower() == key]
        summary["activity_count"] = len([a for a in activities if a["start_date"] >= (date.today() - timedelta(days=days - 1)).isoformat()])
        summary["weekly"] = dashboard_summary(activities, metrics, results, days, garmin)["weekly"]
    return summary


@app.get("/api/activities")
def activities(mode: str = Query(default="demo", pattern="^(demo|live)$"), days: int = Query(default=90, ge=7, le=730), sport: str | None = None) -> list[dict[str, Any]]:
    if mode == "demo":
        all_activities = synthetic_data()[0]
    else:
        all_activities = _db_activities()
    cutoff = (date.today() - timedelta(days=days - 1)).isoformat()
    selected = [a for a in all_activities if a["start_date"] >= cutoff]
    if sport:
        selected = [a for a in selected if a["sport"].lower() == sport.lower()]
    notes = {}
    if mode == "live":
        with connection() as db:
            notes = {row["activity_id"]: {"rpe": row["rpe"], "note": row["note"]} for row in db.execute("SELECT * FROM session_notes")}
    return [
        {k: v for k, v in a.items() if k != "raw"} | {"note": notes.get(a["activity_id"])}
        for a in sorted(selected, key=lambda x: x["start_date"], reverse=True)
    ]


@app.post("/api/sync")
def sync(payload: SyncRequest) -> dict[str, Any]:
    end = date.today()
    start = end - timedelta(days=payload.days - 1)
    try:
        activities_raw, metrics_raw = GarminClient().sync(start, end)
    except GarminApiError as exc:
        cause = exc.__cause__
        category = type(cause).__name__ if cause is not None else type(exc).__name__
        logger.warning("Garmin sync failed: %s", exc, extra={"error_type": category, "status_code": exc.status_code})
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    normalized_activities = [a for raw in activities_raw if (a := normalize_activity(raw))]
    normalized_metrics = [m for raw in metrics_raw if (m := normalize_metric(raw))]
    with connection() as db:
        db.executemany(
            """INSERT INTO activities(activity_id,start_date,sport,name,duration_seconds,distance_meters,average_hr,max_hr,average_speed,calories,training_effect,raw_json,updated_at)
            VALUES(:activity_id,:start_date,:sport,:name,:duration_seconds,:distance_meters,:average_hr,:max_hr,:average_speed,:calories,:training_effect,:raw_json,CURRENT_TIMESTAMP)
            ON CONFLICT(activity_id) DO UPDATE SET start_date=excluded.start_date,sport=excluded.sport,name=excluded.name,duration_seconds=excluded.duration_seconds,distance_meters=excluded.distance_meters,average_hr=excluded.average_hr,max_hr=excluded.max_hr,average_speed=excluded.average_speed,calories=excluded.calories,training_effect=excluded.training_effect,raw_json=excluded.raw_json,updated_at=CURRENT_TIMESTAMP""",
            [{**a, "raw_json": json.dumps(a["raw"], separators=(",", ":"))} for a in normalized_activities],
        )
        db.executemany(
            """INSERT INTO daily_metrics(metric_date,sleep_seconds,sleep_score,hrv_ms,resting_hr,body_battery,stress,raw_json,updated_at)
            VALUES(:metric_date,:sleep_seconds,:sleep_score,:hrv_ms,:resting_hr,:body_battery,:stress,:raw_json,CURRENT_TIMESTAMP)
            ON CONFLICT(metric_date) DO UPDATE SET sleep_seconds=COALESCE(excluded.sleep_seconds,daily_metrics.sleep_seconds),sleep_score=COALESCE(excluded.sleep_score,daily_metrics.sleep_score),hrv_ms=COALESCE(excluded.hrv_ms,daily_metrics.hrv_ms),resting_hr=COALESCE(excluded.resting_hr,daily_metrics.resting_hr),body_battery=COALESCE(excluded.body_battery,daily_metrics.body_battery),stress=COALESCE(excluded.stress,daily_metrics.stress),raw_json=excluded.raw_json,updated_at=CURRENT_TIMESTAMP""",
            [{**m, "raw_json": json.dumps(m["raw"], separators=(",", ":"))} for m in normalized_metrics],
        )
    logger.info("Garmin sync completed", extra={"activities": len(normalized_activities), "daily_records": len(normalized_metrics)})
    return {"status": "synced", "activities": len(normalized_activities), "daily_records": len(normalized_metrics), "from": start.isoformat(), "to": end.isoformat()}


@app.put("/api/activities/{activity_id}/note")
def save_note(activity_id: str, payload: NoteRequest, mode: str = Query(default="live", pattern="^(demo|live)$")) -> dict[str, Any]:
    if mode == "demo":
        raise HTTPException(status_code=403, detail="Demo mode is read-only.")
    with connection() as db:
        found = db.execute("SELECT 1 FROM activities WHERE activity_id=?", (activity_id,)).fetchone()
        if not found:
            raise HTTPException(status_code=404, detail="Activity not found.")
        db.execute("INSERT INTO session_notes(activity_id,rpe,note) VALUES(?,?,?) ON CONFLICT(activity_id) DO UPDATE SET rpe=excluded.rpe,note=excluded.note,updated_at=CURRENT_TIMESTAMP", (activity_id, payload.rpe, payload.note))
    return {"activity_id": activity_id, "rpe": payload.rpe, "note": payload.note}


@app.get("/api/results")
def results(mode: str = Query(default="demo", pattern="^(demo|live)$")) -> list[dict[str, Any]]:
    return synthetic_data()[2] if mode == "demo" else _db_results()


@app.post("/api/results")
def add_result(payload: ResultRequest, mode: str = Query(default="live", pattern="^(demo|live)$")) -> dict[str, Any]:
    if mode == "demo":
        raise HTTPException(status_code=403, detail="Demo mode is read-only.")
    with connection() as db:
        cursor = db.execute("INSERT INTO race_results(event_date,distance_meters,time_seconds,label) VALUES(?,?,?,?)", (payload.event_date.isoformat(), payload.distance_meters, payload.time_seconds, payload.label))
        result_id = cursor.lastrowid
    return {"result_id": result_id, **payload.model_dump()}


static_dir = Path(__file__).resolve().parent / "static"
if static_dir.exists():
    app.mount("/", StaticFiles(directory=static_dir, html=True), name="web")
