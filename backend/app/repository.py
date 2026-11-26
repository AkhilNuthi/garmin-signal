"""All SQL lives here. Functions take an open connection so callers control transactions."""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from typing import Any

from .database import json_load
from .services import normalize as norm

ACTIVITY_COLUMNS = (
    "activity_id", "start_date", "start_time_local", "sport", "name", "duration_seconds", "distance_meters",
    "average_hr", "max_hr", "average_speed", "max_speed", "calories", "training_effect", "anaerobic_te", "te_label",
    "training_load", "hr_zone_1_s", "hr_zone_2_s", "hr_zone_3_s", "hr_zone_4_s", "hr_zone_5_s", "steps",
    "cadence_spm", "stride_cm", "elevation_gain_m", "location_name", "is_pr", "moderate_min", "vigorous_min",
)
DAILY_COLUMNS = (
    "metric_date", "sleep_seconds", "sleep_score", "sleep_qualifier", "sleep_need_min", "deep_s", "light_s", "rem_s",
    "awake_s", "hrv_ms", "hrv_weekly_avg", "hrv_balanced_low", "hrv_balanced_high", "hrv_status", "resting_hr",
    "stress", "stress_qualifier", "body_battery", "bb_high", "bb_low", "bb_charged", "bb_drained",
    "intensity_moderate", "intensity_vigorous", "intensity_goal", "calories_active", "calories_total",
    "floors_up", "floors_goal", "respiration_avg", "spo2_avg", "vo2max", "sleep_start_local", "sleep_end_local",
)
STEP_COLUMNS = ("step_date", "steps", "step_goal", "distance_m")

# Daily summaries carry measured step distance, so they win over the lightweight stats feed.
STEP_SOURCE_PRIORITY = "daily_summary"


def _dump(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def _upsert_sql(table: str, key: str, columns: Iterable[str]) -> str:
    """Build an idempotent upsert for a table whose rows also carry ``raw_json``."""
    cols = [*columns, "raw_json"]
    updates = ",".join(f"{c}=excluded.{c}" for c in cols if c != key)
    return (
        f"INSERT INTO {table}({','.join(cols)},updated_at) VALUES({','.join(':' + c for c in cols)},CURRENT_TIMESTAMP) "
        f"ON CONFLICT({key}) DO UPDATE SET {updates},updated_at=CURRENT_TIMESTAMP"
    )


_ACTIVITY_UPSERT = _upsert_sql("activities", "activity_id", ACTIVITY_COLUMNS)
_DAILY_UPSERT = _upsert_sql("daily_metrics", "metric_date", DAILY_COLUMNS)


# --- activities -------------------------------------------------------------------------------

def upsert_activities(db: sqlite3.Connection, rows: Iterable[dict[str, Any]]) -> int:
    payload = [{**{c: row.get(c) for c in ACTIVITY_COLUMNS}, "raw_json": _dump(row["raw"])} for row in rows]
    db.executemany(_ACTIVITY_UPSERT, payload)
    return len(payload)


def list_activities(db: sqlite3.Connection, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
    sql = f"SELECT {','.join(ACTIVITY_COLUMNS)} FROM activities WHERE (? IS NULL OR start_date >= ?) AND (? IS NULL OR start_date <= ?) ORDER BY start_date DESC, start_time_local DESC"
    return [dict(row) for row in db.execute(sql, (start, start, end, end))]


def activity_exists(db: sqlite3.Connection, activity_id: str) -> bool:
    return db.execute("SELECT 1 FROM activities WHERE activity_id=?", (activity_id,)).fetchone() is not None


# --- daily wellness ---------------------------------------------------------------------------

def upsert_daily(db: sqlite3.Connection, day: str, source_payloads: dict[str, dict[str, Any]]) -> None:
    """Merge per-source payloads into the stored raw document and re-derive all columns."""
    row = db.execute("SELECT raw_json FROM daily_metrics WHERE metric_date=?", (day,)).fetchone()
    raw = norm.merge_sources(json_load(row[0], None) if row else None, source_payloads)
    _write_daily(db, day, raw)


def _write_daily(db: sqlite3.Connection, day: str, raw: dict[str, Any]) -> None:
    db.execute(_DAILY_UPSERT, {**norm.normalize_daily(raw, day), "raw_json": _dump(raw)})
    if step_day := norm.step_day_from_daily(raw, day):
        upsert_step_days(db, [step_day], STEP_SOURCE_PRIORITY)


def list_daily(db: sqlite3.Connection, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
    sql = f"SELECT {','.join(DAILY_COLUMNS)} FROM daily_metrics WHERE (? IS NULL OR metric_date >= ?) AND (? IS NULL OR metric_date <= ?) ORDER BY metric_date"
    return [dict(row) for row in db.execute(sql, (start, start, end, end))]


# --- steps ------------------------------------------------------------------------------------

def upsert_step_days(db: sqlite3.Connection, rows: Iterable[dict[str, Any]], source: str) -> int:
    payload = [{**{c: row.get(c) for c in STEP_COLUMNS}, "source": source, "priority": STEP_SOURCE_PRIORITY} for row in rows]
    db.executemany(
        """INSERT INTO daily_steps(step_date,steps,step_goal,distance_m,source,updated_at)
        VALUES(:step_date,:steps,:step_goal,:distance_m,:source,CURRENT_TIMESTAMP)
        ON CONFLICT(step_date) DO UPDATE SET steps=excluded.steps,
            step_goal=COALESCE(excluded.step_goal,daily_steps.step_goal),
            distance_m=COALESCE(excluded.distance_m,daily_steps.distance_m),
            source=excluded.source, updated_at=CURRENT_TIMESTAMP
        WHERE excluded.source = :priority OR daily_steps.source <> :priority""",
        payload,
    )
    return len(payload)


def list_step_days(db: sqlite3.Connection, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
    sql = "SELECT step_date,steps,step_goal,distance_m FROM daily_steps WHERE (? IS NULL OR step_date >= ?) AND (? IS NULL OR step_date <= ?) ORDER BY step_date"
    return [dict(row) for row in db.execute(sql, (start, start, end, end))]


def step_dates(db: sqlite3.Connection, start: str, end: str) -> set[str]:
    return {r[0] for r in db.execute("SELECT step_date FROM daily_steps WHERE step_date BETWEEN ? AND ?", (start, end))}


# --- notes, results, journal ------------------------------------------------------------------

def list_notes(db: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    return {row["activity_id"]: {"rpe": row["rpe"], "note": row["note"]} for row in db.execute("SELECT activity_id,rpe,note FROM session_notes")}


def save_note(db: sqlite3.Connection, activity_id: str, rpe: int, note: str) -> None:
    db.execute(
        "INSERT INTO session_notes(activity_id,rpe,note) VALUES(?,?,?) ON CONFLICT(activity_id) DO UPDATE SET rpe=excluded.rpe,note=excluded.note,updated_at=CURRENT_TIMESTAMP",
        (activity_id, rpe, note),
    )


def list_results(db: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(row) for row in db.execute("SELECT * FROM race_results ORDER BY event_date DESC")]


def add_result(db: sqlite3.Connection, event_date: str, distance_meters: float, time_seconds: float, label: str) -> int:
    cursor = db.execute(
        "INSERT INTO race_results(event_date,distance_meters,time_seconds,label) VALUES(?,?,?,?)",
        (event_date, distance_meters, time_seconds, label),
    )
    return int(cursor.lastrowid)


def delete_result(db: sqlite3.Connection, result_id: int) -> bool:
    return db.execute("DELETE FROM race_results WHERE result_id=?", (result_id,)).rowcount > 0


def _entry(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "date": row["entry_date"], "mood": row["mood"], "energy": row["energy"], "note": row["note"],
        "tags": json_load(row["tags_json"], []), "updated_at": row["updated_at"],
    }


def list_journal_entries(db: sqlite3.Connection, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
    sql = "SELECT * FROM journal_entries WHERE (? IS NULL OR entry_date >= ?) AND (? IS NULL OR entry_date <= ?) ORDER BY entry_date"
    return [_entry(row) for row in db.execute(sql, (start, start, end, end))]


def upsert_journal_entry(db: sqlite3.Connection, day: str, mood: int | None, energy: int | None, note: str, tags: list[str]) -> dict[str, Any]:
    db.execute(
        """INSERT INTO journal_entries(entry_date,mood,energy,note,tags_json,updated_at) VALUES(?,?,?,?,?,CURRENT_TIMESTAMP)
        ON CONFLICT(entry_date) DO UPDATE SET mood=excluded.mood,energy=excluded.energy,note=excluded.note,
            tags_json=excluded.tags_json,updated_at=CURRENT_TIMESTAMP""",
        (day, mood, energy, note, _dump(tags)),
    )
    return _entry(db.execute("SELECT * FROM journal_entries WHERE entry_date=?", (day,)).fetchone())


def delete_journal_entry(db: sqlite3.Connection, day: str) -> bool:
    return db.execute("DELETE FROM journal_entries WHERE entry_date=?", (day,)).rowcount > 0


# --- preferences and sync state ---------------------------------------------------------------

def get_preferences(db: sqlite3.Connection) -> dict[str, Any]:
    return {row[0]: json_load(row[1]) for row in db.execute("SELECT preference_key,value_json FROM preferences")}


def set_preference(db: sqlite3.Connection, key: str, value: Any) -> None:
    if value is None:
        db.execute("DELETE FROM preferences WHERE preference_key=?", (key,))
    else:
        db.execute(
            "INSERT INTO preferences(preference_key,value_json) VALUES(?,?) ON CONFLICT(preference_key) DO UPDATE SET value_json=excluded.value_json",
            (key, _dump(value)),
        )


def get_home(db: sqlite3.Connection, *, outlines: bool = False) -> dict[str, Any] | None:
    """The stored home location; outlines are only loaded when asked for (they're the bulky part)."""
    row = db.execute("SELECT summary_json, outlines_json FROM home_location WHERE id=1").fetchone()
    if not row:
        return None
    home = json_load(row[0])
    if outlines:
        shapes = json_load(row[1])
        for level, data in home["levels"].items():
            if data:
                data["outline"] = shapes.get(level)
    return home


def set_home(db: sqlite3.Connection, home: dict[str, Any]) -> None:
    summary = {**home, "levels": {k: ({kk: vv for kk, vv in v.items() if kk != "outline"} if v else None) for k, v in home["levels"].items()}}
    shapes = {k: v.get("outline") for k, v in home["levels"].items() if v}
    db.execute(
        "INSERT INTO home_location(id,summary_json,outlines_json,updated_at) VALUES(1,?,?,CURRENT_TIMESTAMP) "
        "ON CONFLICT(id) DO UPDATE SET summary_json=excluded.summary_json, outlines_json=excluded.outlines_json, updated_at=CURRENT_TIMESTAMP",
        (_dump(summary), _dump(shapes)),
    )


def clear_home(db: sqlite3.Connection) -> None:
    db.execute("DELETE FROM home_location WHERE id=1")


PREDICTION_COLUMNS = ("model", "model_version", "target", "target_date", "point", "lo", "hi", "coverage", "baseline_skill")


def upsert_predictions(db: sqlite3.Connection, rows: Iterable[dict[str, Any]]) -> int:
    """A newer forecast for the same model, target and date replaces the older one."""
    payload = [{c: row.get(c) for c in PREDICTION_COLUMNS} for row in rows]
    db.executemany(
        f"INSERT INTO predictions({','.join(PREDICTION_COLUMNS)}) VALUES({','.join(':' + c for c in PREDICTION_COLUMNS)}) "
        "ON CONFLICT(model, target, target_date) DO UPDATE SET "
        + ",".join(f"{c}=excluded.{c}" for c in PREDICTION_COLUMNS[4:] + ("model_version",)) + ", created_at=CURRENT_TIMESTAMP",
        payload,
    )
    return len(payload)


def list_predictions(db: sqlite3.Connection, target: str | None = None, since: str | None = None) -> list[dict[str, Any]]:
    sql = (f"SELECT {','.join(PREDICTION_COLUMNS)}, created_at FROM predictions "
           "WHERE (? IS NULL OR target = ?) AND (? IS NULL OR target_date >= ?) ORDER BY target, target_date, model")
    return [dict(row) for row in db.execute(sql, (target, target, since, since))]


def latest_prediction_at(db: sqlite3.Connection) -> str | None:
    """When the worker last stored a prediction, as ISO 8601 UTC (SQLite's CURRENT_TIMESTAMP is UTC)."""
    value = db.execute("SELECT MAX(created_at) FROM predictions").fetchone()[0]
    return f"{value.replace(' ', 'T')}Z" if value else None


# --- weather ----------------------------------------------------------------------------------

WEATHER_COLUMNS = ("obs_date", "hour", "temp_c", "dew_point_c", "rh", "apparent_c")


def upsert_weather(db: sqlite3.Connection, rows: Iterable[dict[str, Any]]) -> int:
    payload = [{c: row.get(c) for c in WEATHER_COLUMNS} for row in rows]
    db.executemany(
        """INSERT INTO weather_hourly(obs_date,hour,temp_c,dew_point_c,rh,apparent_c)
        VALUES(:obs_date,:hour,:temp_c,:dew_point_c,:rh,:apparent_c)
        ON CONFLICT(obs_date,hour) DO UPDATE SET temp_c=excluded.temp_c,dew_point_c=excluded.dew_point_c,
            rh=excluded.rh,apparent_c=excluded.apparent_c""",
        payload,
    )
    return len(payload)


def list_weather(db: sqlite3.Connection, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
    sql = f"SELECT {','.join(WEATHER_COLUMNS)} FROM weather_hourly WHERE (? IS NULL OR obs_date >= ?) AND (? IS NULL OR obs_date <= ?) ORDER BY obs_date, hour"
    return [dict(row) for row in db.execute(sql, (start, start, end, end))]


def last_weather_date(db: sqlite3.Connection) -> str | None:
    return db.execute("SELECT MAX(obs_date) FROM weather_hourly").fetchone()[0]


# --- GPS tracks -------------------------------------------------------------------------------

NON_GPS_SPORTS = ("Badminton", "Strength", "Cardio", "Yoga", "Racquet")
TRACK_MAX_ATTEMPTS = 3


def tracks_pending(db: sqlite3.Connection, limit: int) -> list[str]:
    """Activities with a start position whose track was never fetched (or failed < 3 times), newest first."""
    marks = ",".join("?" * len(NON_GPS_SPORTS))
    sql = f"""SELECT a.activity_id FROM activities a LEFT JOIN activity_tracks t USING (activity_id)
        WHERE json_extract(a.raw_json, '$.startLatitude') IS NOT NULL AND a.sport NOT IN ({marks})
          AND (t.activity_id IS NULL OR (t.status = 'error' AND t.attempts < ?))
        ORDER BY a.start_date DESC, a.activity_id DESC LIMIT ?"""
    return [r[0] for r in db.execute(sql, (*NON_GPS_SPORTS, TRACK_MAX_ATTEMPTS, limit))]


def upsert_track(db: sqlite3.Connection, activity_id: str, track: dict[str, Any], source: str = "details") -> None:
    bbox = track.get("bbox") or (None, None, None, None)
    db.execute(
        """INSERT INTO activity_tracks(activity_id,status,source,segments_json,points_raw,points_kept,
            min_lat,min_lon,max_lat,max_lon,attempts,last_error,fetched_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,1,NULL,strftime('%Y-%m-%dT%H:%M:%SZ','now'))
        ON CONFLICT(activity_id) DO UPDATE SET status=excluded.status,source=excluded.source,
            segments_json=excluded.segments_json,points_raw=excluded.points_raw,points_kept=excluded.points_kept,
            min_lat=excluded.min_lat,min_lon=excluded.min_lon,max_lat=excluded.max_lat,max_lon=excluded.max_lon,
            attempts=activity_tracks.attempts+1,last_error=NULL,fetched_at=excluded.fetched_at""",
        (activity_id, track["status"], source, _dump(track.get("segments") or []),
         track.get("points_raw"), track.get("points_kept"), *bbox),
    )


def record_track_failure(db: sqlite3.Connection, activity_id: str, status: str, error: str | None = None) -> None:
    """Mark a track ``unavailable`` (permanent) or ``error`` (retried until TRACK_MAX_ATTEMPTS)."""
    db.execute(
        """INSERT INTO activity_tracks(activity_id,status,attempts,last_error,fetched_at)
        VALUES(?,?,1,?,strftime('%Y-%m-%dT%H:%M:%SZ','now'))
        ON CONFLICT(activity_id) DO UPDATE SET status=excluded.status,attempts=activity_tracks.attempts+1,
            last_error=excluded.last_error,fetched_at=excluded.fetched_at""",
        (activity_id, status, error),
    )


def list_tracks(db: sqlite3.Connection) -> list[dict[str, Any]]:
    """Stored ``ok`` tracks with their activity's date and sport, oldest first."""
    sql = """SELECT t.activity_id, a.start_date, a.start_time_local, a.sport, t.segments_json
        FROM activity_tracks t JOIN activities a USING (activity_id)
        WHERE t.status = 'ok' ORDER BY a.start_date, a.start_time_local, t.activity_id"""
    return [{**{k: r[k] for k in ("activity_id", "start_date", "start_time_local", "sport")},
             "segments": json_load(r["segments_json"], [])} for r in db.execute(sql)]


def replace_explorer(db: sqlite3.Connection, state: dict[str, Any]) -> None:
    z = state["zoom"]
    db.execute("DELETE FROM explorer_tiles")
    db.execute("DELETE FROM activity_explorer")
    db.executemany(
        "INSERT INTO explorer_tiles(z,x,y,first_activity_id,first_date,last_date,visit_count) VALUES(?,?,?,?,?,?,?)",
        [(z, x, y, t["first_activity_id"], t["first_date"], t["last_date"], t["visit_count"]) for (x, y), t in state["tiles"].items()],
    )
    db.executemany(
        """INSERT INTO activity_explorer(activity_id,start_date,tiles_visited,new_tiles,total_after,max_square_after,cluster_after)
        VALUES(:activity_id,:start_date,:tiles_visited,:new_tiles,:total_after,:max_square_after,:cluster_after)""",
        state["activities"],
    )


def get_explorer(db: sqlite3.Connection) -> dict[str, Any]:
    """The stored explorer state, shaped like ``explorer.build`` output."""
    tiles = {(r["x"], r["y"]): {k: r[k] for k in ("first_activity_id", "first_date", "last_date", "visit_count")}
             for r in db.execute("SELECT * FROM explorer_tiles")}
    zoom = db.execute("SELECT MAX(z) FROM explorer_tiles").fetchone()[0] or 14
    activities = [dict(r) for r in db.execute("SELECT * FROM activity_explorer ORDER BY start_date, rowid")]
    return {"zoom": zoom, "tiles": tiles, "activities": activities}


def explorer_daily(db: sqlite3.Connection, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
    """Per-day explorer counts for the ML export: no tile ids, no geometry. Only days with a GPS activity."""
    out: dict[str, dict[str, Any]] = {}
    for r in db.execute("SELECT * FROM activity_explorer ORDER BY start_date, rowid"):
        day = out.setdefault(r["start_date"], {"date": r["start_date"], "new_tiles": 0, "gps_activities": 0})
        day["new_tiles"] += r["new_tiles"]
        day["gps_activities"] += 1
        day["explored_tiles_total"] = r["total_after"]
        day["max_square"] = r["max_square_after"]
    return [d for d in out.values() if (start is None or d["date"] >= start) and (end is None or d["date"] <= end)]


def list_privacy_zones(db: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(r) for r in db.execute("SELECT zone_id, lat, lon, radius_m, label FROM privacy_zones ORDER BY zone_id")]


def add_privacy_zone(db: sqlite3.Connection, lat: float, lon: float, radius_m: int, label: str | None) -> int:
    cursor = db.execute("INSERT INTO privacy_zones(lat,lon,radius_m,label) VALUES(?,?,?,?)", (lat, lon, radius_m, label))
    return int(cursor.lastrowid or 0)


def delete_privacy_zone(db: sqlite3.Connection, zone_id: int) -> bool:
    return db.execute("DELETE FROM privacy_zones WHERE zone_id=?", (zone_id,)).rowcount > 0


# --- weekly reports ---------------------------------------------------------------------------

def upsert_weekly_report(db: sqlite3.Connection, week_start: str, facts: dict[str, Any], body_md: str, generator: str, grounded: bool) -> None:
    db.execute(
        """INSERT INTO weekly_reports(week_start,facts_json,body_md,generator,grounded,created_at)
        VALUES(?,?,?,?,?,strftime('%Y-%m-%dT%H:%M:%SZ','now'))
        ON CONFLICT(week_start) DO UPDATE SET facts_json=excluded.facts_json,body_md=excluded.body_md,
            generator=excluded.generator,grounded=excluded.grounded,created_at=excluded.created_at""",
        (week_start, _dump(facts), body_md, generator, int(grounded)),
    )


def _report(row: sqlite3.Row) -> dict[str, Any]:
    return {"week_start": row["week_start"], "facts": json_load(row["facts_json"], {}), "body_md": row["body_md"],
            "generator": row["generator"], "grounded": bool(row["grounded"]), "created_at": row["created_at"]}


def list_weekly_reports(db: sqlite3.Connection, limit: int = 8) -> list[dict[str, Any]]:
    return [_report(r) for r in db.execute("SELECT * FROM weekly_reports ORDER BY week_start DESC LIMIT ?", (limit,))]


def get_weekly_report(db: sqlite3.Connection, week_start: str) -> dict[str, Any] | None:
    row = db.execute("SELECT * FROM weekly_reports WHERE week_start=?", (week_start,)).fetchone()
    return _report(row) if row else None


def get_sync_state(db: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    return {row["stream"]: dict(row) for row in db.execute("SELECT * FROM sync_state")}


def record_sync(db: sqlite3.Connection, stream: str, *, synced_through: str | None = None, rows: int | None = None, error: str | None = None) -> None:
    if error is not None:
        db.execute(
            "INSERT INTO sync_state(stream,last_error) VALUES(?,?) ON CONFLICT(stream) DO UPDATE SET last_error=excluded.last_error",
            (stream, error),
        )
        return
    db.execute(
        """INSERT INTO sync_state(stream,last_synced_date,last_success_at,last_error,last_rows)
        VALUES(?,?,strftime('%Y-%m-%dT%H:%M:%SZ','now'),NULL,?)
        ON CONFLICT(stream) DO UPDATE SET
            last_synced_date=MAX(COALESCE(sync_state.last_synced_date,''),excluded.last_synced_date),
            last_success_at=excluded.last_success_at,last_error=NULL,last_rows=excluded.last_rows""",
        (stream, synced_through, rows),
    )


def data_range(db: sqlite3.Connection) -> dict[str, str | None]:
    row = db.execute(
        """SELECT MIN(d), MAX(d) FROM (
            SELECT start_date AS d FROM activities UNION ALL SELECT metric_date FROM daily_metrics
            UNION ALL SELECT step_date FROM daily_steps)"""
    ).fetchone()
    return {"first": row[0], "last": row[1]}


# --- reprocessing -----------------------------------------------------------------------------

def reprocess_all(db: sqlite3.Connection) -> dict[str, int]:
    """Re-derive every column from stored raw JSON (and scrub personal identifiers)."""
    activities = 0
    for activity_id, raw_json in db.execute("SELECT activity_id, raw_json FROM activities").fetchall():
        raw = json_load(raw_json, {})
        if (row := norm.normalize_activity(raw)) is None:
            continue
        values = {c: row.get(c) for c in ACTIVITY_COLUMNS if c != "activity_id"}
        assignments = ",".join(f"{c}=:{c}" for c in values)
        db.execute(f"UPDATE activities SET {assignments},raw_json=:raw_json WHERE activity_id=:id", {**values, "raw_json": _dump(row["raw"]), "id": activity_id})
        activities += 1
    days = 0
    for day, raw_json in db.execute("SELECT metric_date, raw_json FROM daily_metrics").fetchall():
        raw = norm.scrub(json_load(raw_json, {}))
        _write_daily(db, day, raw)
        days += 1
    set_preference(db, "normalizer_version", norm.NORMALIZER_VERSION)
    from .services import explorer  # local: explorer imports this module

    explorer.rebuild(db)  # dates and sports may have been re-derived
    return {"activities": activities, "daily": days}


def reprocess_if_outdated(db: sqlite3.Connection) -> dict[str, int] | None:
    current = get_preferences(db).get("normalizer_version") or 0
    if current >= norm.NORMALIZER_VERSION:
        return None
    return reprocess_all(db)
