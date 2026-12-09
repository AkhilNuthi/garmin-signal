# API endpoints used by Garmin Signal

This inventory covers the Garmin Connect Personal API calls made by the backend and the local HTTP API called by the frontend. Interactive OpenAPI docs are served at `/docs` while the backend runs.

## Garmin Connect Personal API

| Method and endpoint | One-line description |
| --- | --- |
| `POST /personalapitoken-service/personal-api/personal-api-key/token` | Exchanges the Garmin Personal API key for a bearer access token. |
| `GET /activitylist-service/activities/search/activities?start&limit&startDate&endDate` | Lists activities in the requested inclusive date range using offset pagination. |
| `GET /sleep-service/sleep/dailySleepSummariesByDate?startDate&endDate` | Daily sleep summaries (score, stages, sleep need, SpO₂, respiration). |
| `GET /hrv-service/hrv/daily/{startDate}/{endDate}` | Nightly HRV, weekly average, baseline band and status. |
| `GET /usersummary-service/v2/dailysummaries?startDate&endDate` | Daily summaries (steps vs goal, floors, resting HR, stress, intensity minutes, calories, Body Battery). |
| `GET /wellness-service/wellness/bodyBattery/reports/daily?startDate&endDate` | Daily Body Battery charged/drained report. |
| `GET /metrics-service/metrics/maxmet/daily/{startDate}/{endDate}` | Daily VO₂ max estimates (optional; failures never fail a sync). |
| `GET /usersummary-service/stats/steps/daily/{startDate}/{endDate}` | Lightweight daily step totals used to backfill the lifetime step journey. |
| `GET /activity-service/activity/{activityId}/details?maxChartSize=1&maxPolylineSize=10000` | Per-activity details; only `geoPolylineDTO.polyline` (the GPS track) is used. Up to 20 per sync, 1 s apart. |

Base URL: `https://personal.connectapi.garmin.com` (configurable with `GARMIN_API_BASE`).

- **Auth:** data calls use a bearer token. A 401 triggers one token refresh and a retry.
- **Rate limiting and transient errors:** 429, 502, 503 and 504 responses are retried up to three times. The client honours `Retry-After` when Garmin sends it, and otherwise backs off exponentially.
- **Chunking:** Garmin documents no range limits, so wellness, VO₂ max and steps are requested in 28-day windows.
- **Sync windows:** syncs are incremental per stream, resuming from the last synced date minus a 3-day overlap.
- **Storage:** raw daily payloads are stored namespaced by source (`summary`, `sleep`, `hrv`, `body_battery`, `vo2max`). A source missing from a later sync never erases data stored earlier.
- **Privacy:** owner names, profile IDs and device IDs are removed before anything is stored.

## Local Garmin Signal API

Every read endpoint accepts `mode=demo|live` (default `demo`):

- `demo` reads a deterministic synthetic athlete.
- `live` reads the local SQLite database.

Every write endpoint returns **403** in demo mode.

| Method and route | One-line description |
| --- | --- |
| `GET /api/health` | Reports that the backend is responding, with its version. |
| `GET /api/settings` | Key status, preferences, schema/normalizer versions, data range, per-stream sync state and `forecasts` (`enabled`, `last_prediction_at`). |
| `PUT /api/preferences` | Partial update of `garmin_10k_minutes`, `journey_start_date`, `stride_length_cm`, `sync_daily_at`, `timezone`, `check_updates`, `forecasts_enabled`, `weather_enabled`, `tracks_enabled`, `llm_provider` (`ollama`, `anthropic` or `off`), `ollama_model`, `anthropic_model`, `ask_memory_enabled` (use learned examples in answers); `null` clears a value. |
| `GET /api/logs?limit&level` | Recent redacted backend diagnostics, optionally filtered by severity. |
| `GET /api/updates` | `{current, latest, available, url, checked_at, error}`. Asks GitLab (`nuthi.bng43/garmin_dashboard` releases, falling back to `vX.Y.Z` tags) with a plain GET and `User-Agent: garmin-signal/<version>`; cached 12 h (15 min after a failure), 5 s timeout. Network problems give `available: false` and a short `error`, never a 500. Off when the `check_updates` preference is `false` or `SIGNAL_UPDATE_CHECK=off` (the environment wins); then no request is made. |
| `GET /api/backup` | Downloads a consistent snapshot of the database as `garmin-signal-backup-YYYY-MM-DD.sqlite3`. The `secrets` table (Garmin key) is emptied in the copy. |
| `POST /api/restore` | Body: the backup file as raw bytes (`application/octet-stream`, ≤ 512 MB, else **413**). Validates it (**400** for junk, damaged files or backups from a newer Signal), keeps a safety copy of the current database in `backups/`, keeps the current Garmin key, swaps the file and migrates it. **409** while a sync runs. Returns `{schema_version, restored_from_version, data_range, safety_copy}`. |
| `POST /api/sync` | Incremental sync of activities, wellness and VO₂ max. Body `{full?: bool, days?: 7–730}`. **409** if a sync is already running, **502** on Garmin failures. |
| `POST /api/sync/steps` | Backfills daily steps from `journey_start_date` (or body `start_date`). Skips chunks already stored. **400** if no start date is set. |
| `GET /api/sync/status` | Per-stream sync state and the stored data range. |
| `GET /api/today` | Today snapshot (see below). |
| `GET /api/journal?month=YYYY-MM` | Month calendar: per-day activities, load, steps vs goal, sleep score, readiness and entry summary, plus month totals. |
| `GET /api/journal/heatmap?metric=minutes\|load\|steps&days=28–730` | Daily values for the year heatmap. |
| `GET /api/journal/{date}` | One day: full activity summaries with RPE notes, the wellness snapshot, readiness and the journal entry. |
| `PUT /api/journal/{date}` | Save the day's entry: `{mood?: 1–5, energy?: 1–5, note ≤ 2000, tags ≤ 8 × 24 chars}`. Future dates return **422**. |
| `DELETE /api/journal/{date}` | Delete the day's entry (**204**, or **404** if none exists). |
| `GET /api/training?days&sport` | Training view (see below). |
| `GET /api/activities?days&sport&q&limit&offset` | Paginated activity summaries `{total, sports, items}`. |
| `PUT /api/activities/{activity_id}/note` | Save an RPE (1–10) and a short note for a stored activity. |
| `GET /api/results` · `POST /api/results` · `DELETE /api/results/{id}` | Race and time-trial results that anchor the 10K projection. |
| `GET /api/recovery?days=7–365` | Recovery series (see below). |
| `GET /api/journey` | The step expedition (see below). |
| `GET /api/achievements` | Streaks (step goal, active days, journal) and badges with `earned_on` dates and progress from 0 to 1. |

**`GET /api/today`** returns:
- `readiness` with its component breakdown
- last night's `sleep`, `body_battery` and `steps`
- weekly `intensity_week` and `streaks`
- a Monday–Sunday `week` strip and the `latest_activity`
- week-over-week `observations`
- a `journey` teaser and the `latest_badge`
- `as_of` dates that flag stale data

**`GET /api/training`** returns:
- `kpis` and `weekly` volume by sport
- `load`: daily load, a 7-day acute series, a 28-day chronic series and the ACWR
- HR `zones`, the `sports` mix and `te_labels`
- the `vo2max` trend, personal `records` and the 10K `forecast`

**`GET /api/recovery`** returns:
- `readiness` (today's value plus a series)
- nightly `hrv` with Garmin's balanced band
- `sleep` stages per night
- `resting_hr` with a 30-day baseline
- `stress`, the `body_battery` range and `averages`

**`GET /api/journey`** returns:
- lifetime `totals` (steps, distance, stride and its source) and `earth` progress, where 50M steps = 100%
- the five step `milestones` (1M, 5M, 10M, 25M, 50M) with `reached_on` dates and ETAs
- distance `landmarks` and `next_landmark`
- `everest`: floors × 3 m against 8,848.86 m
- `fun_facts`, `best_day` and a downsampled cumulative `series`

## Home location

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/home` | Stored home location, with simplified city, state and country outlines (GeoJSON MultiPolygon) for the globe. `null` until one is set; always `null` in demo mode. |
| `PUT` | `/api/home?mode=live` | Body `{"query": "Bengaluru"}`. Makes one OpenStreetMap Nominatim lookup (three requests, about 4 s) and stores the home point, perimeters and outlines. Returns 404 for unknown places and 502 for network errors. |
| `DELETE` | `/api/home?mode=live` | Removes the home location. |

When a home is set, `/api/journey` adds:
- `home`
- `geo_milestones`: city, state, country, then Earth, each with `distance_m`, `reached_on`, `remaining_m`, `times` and `eta`
- `next_geo_milestone`
- landmarks that are great-circle distances to real cities

## Local password (optional)

Off by default. Once a password is set, every `/api/*` request needs a session cookie, otherwise it returns **401** `{"detail": "Sign in to continue."}`. Exceptions:
- `GET /api/health`, `GET /api/auth/status` and `POST /api/auth/login` stay open.
- `/api/v1/*` also accepts `Authorization: Bearer <ML_INGEST_TOKEN>`, so the forecasting worker keeps working. The token opens nothing outside `/api/v1`.
- The frontend's static files are always served; the app shows a lock screen.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/auth/status` | `{enabled, authenticated}`. `authenticated` is `true` when no password is set or this browser is signed in. |
| `POST` | `/api/auth/login` | Body `{"password": "…"}`. Sets the session cookie. **401** for a wrong password, **409** when no password is set, **429** with `Retry-After` while locked out. |
| `POST` | `/api/auth/logout` | Clears the session cookie. |
| `PUT` | `/api/auth/password` | Body `{"current_password"?: "…", "new_password": "…"}` (at least 8 characters). Sets or changes the password; `current_password` is required once one is set (**403** if wrong). Signs out every other browser and returns a fresh cookie to this one. |
| `DELETE` | `/api/auth/password` | Body `{"current_password": "…"}`. Turns the password off (**403** if wrong). |

- The password is stored as a salted scrypt hash in the local `secrets` table.
- The session cookie is `HttpOnly`, `SameSite=Strict` and lasts 30 days. It is HMAC-signed with a random key kept in the database, so restarts keep you signed in.
- After 5 wrong passwords in a row, sign-in is locked for 30 seconds, then 60, 120 and so on, up to an hour. A correct password resets the counter.
- **Forgotten password:** start the app once with `SIGNAL_RESET_PASSWORD=1` (in `.env`, or `docker compose run -e SIGNAL_RESET_PASSWORD=1 …`). This removes the password and logs a warning. Remove the variable again afterwards, otherwise every restart turns the password off.

## AI assistants, weather and weekly reports

All AI features run on one set of **read-only tools** (`backend/app/agent/tools.py`), shared by MCP, Ask Signal and the weekly report. Tools never return raw Garmin payloads or coordinates, and they do the arithmetic (`summarize_metric`, `compare_periods`, `tag_effect`) so a model never has to.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/mcp/` | MCP (streamable HTTP, stateless, JSON responses) over **your own data**. Always needs `Authorization: Bearer <agent token>`, password or not. **401** otherwise. Accepts only localhost `Host` headers plus `SIGNAL_ALLOWED_HOSTS`. |
| `POST` | `/mcp-demo/` | The same tools over the **demo athlete**, with no token. |
| `GET` | `/api/agent/token` | `{token, mcp_url, demo_mcp_url}` for Settings → AI assistants. Live only (**403** in demo mode). |
| `POST` | `/api/agent/token/rotate` | New agent token; the old one stops working at once. |
| `POST` | `/api/ask?mode=` | Body `{question (1–500 chars), history? (≤12 {role, text, sources? (≤8 {tool, args} with scalar args)}), hint? (≤300 chars), retry_of? (an answer_id)}`; send each earlier answer's `sources` back so follow-ups can repeat its lookups. `hint` and `retry_of` retry a wrong answer with the person's comment (filtered like any free text). Returns `{answer_id (32 hex characters, also in that question's `ask_timings.jsonl` line), answer, kind ("data" \| "general" \| "mixed", decided from the tools used), sources: [{tool, args, ok}], grounding: {checked, unsupported, verified, repaired?, nudged?, general?}, follow_ups (2–3 suggested questions), provider, model, prompt_version, privacy, rounds, usage, latency_ms, timings, memory_hits (ids of learned examples used)}`. `prompt_version` is a 12-character hash of the system prompt and tool schemas. `timings` splits the time into model (with Ollama's load / prompt / generate), tools and grounding. **503** when the model is off or unreachable (the detail says how to fix it), **409** while another question is being answered. |
| `POST` | `/api/ask/stream?mode=` | Same body and errors as `/api/ask`, but replies with Server-Sent Events: `{type: "tool", tool, args}` when a lookup starts, `{type: "text", delta}` as the answer is written, `{type: "reset", reason?}` when the text so far should be discarded (it came before a tool call, or the numbers are being corrected), then `{type: "done", result}` with the same object `/api/ask` returns, or `{type: "error", detail}`. Claude answers arrive in one piece; Ollama streams. |
| `POST` | `/api/ask/feedback` | Body `{answer_id, rating ("up" \| "down"), comment? (≤500 chars)}`. Appends `{timestamp, answer_id, rating, comment, question, answer, kind, model, provider, prompt_version, mode, memory_hits, retry_of?}` to `ask_feedback.jsonl` next to the timings log (`ASK_FEEDBACK_FILE` overrides). The answer is looked up server-side among the last 200 answers, then at the end of `ask_timings.jsonl` (so ratings work after a restart; `answer` is then `null`); **404** if it isn't found. Returns `{saved, answer_id, rating, learned, retry}`: `learned` when a thumbs up stored or strengthened a learned example, `retry` for a thumbs down with a comment (offer a retry with it as `hint`). Needs the app password when one is set; **403** under `SIGNAL_DEMO_ONLY`. |
| `GET` | `/api/ask/memory` | What Ask learned from thumbs up: `{enabled, count, examples: [{id, signature, tools: [{tool, args}], phrasings (≤3), strength, source ("thumbs_up" \| "corrected"), created, last_used}]}`, strongest first. Tool plans only, never answer text; time arguments read `<window>`. **403** under `SIGNAL_DEMO_ONLY`. |
| `DELETE` | `/api/ask/memory/{id}` | Forget one example (**204**; **404** if unknown). **403** under `SIGNAL_DEMO_ONLY`. |
| `DELETE` | `/api/ask/memory` | Forget every example (**204**). **403** under `SIGNAL_DEMO_ONLY`. |
| `GET` | `/api/llm/status` | `{provider, model, reachable, error, privacy ("local" \| "sent_to_anthropic" \| null), feedback (false under `SIGNAL_DEMO_ONLY`), anthropic_key_source, ollama_url}`. For Ollama also `{profile, num_ctx, num_predict, keep_alive}`; when the model isn't pulled, `models` (what is); when it's loaded, `{loaded, gpu_percent, size_bytes, vram_bytes, context_length?, gpu_hint?}` from Ollama's `/api/ps` (`gpu_hint` appears below 100%). `error` gives the exact command to fix the setup (`ollama serve`, `ollama pull <model>`). |
| `GET` | `/api/ai/health?days=1–90&recent=0–20` | Ask Signal health from the local logs (`ask_timings.jsonl`, `ask_feedback.jsonl`; `ASK_TIMINGS_FILE` / `ASK_FEEDBACK_FILE`): `{days, since, questions, small_talk, latency_p50_ms, latency_p95_ms, verified_rate, repair_rate, tokens_per_s, feedback: {up, down, up_rate}, memory: {examples, corrected, used_rate, with_memory: {up, down, up_rate}, without_memory: {…}}, by_model: [{provider, model, …same stats}], by_prompt_version: [{prompt_version, …}], recent_down: [{timestamp, answer_id, model, prompt_version, question}]}`. Rates are 0–1; latency and grounding exclude fixed small-talk replies; one rating per `answer_id` (the latest). Only the last ~4 MB of each log is read and malformed lines are skipped. With `SIGNAL_DEMO_ONLY=1`, `recent_down[].question` is `null`. |
| `POST` | `/api/llm/unload` | Frees the local model's memory now (Ollama `/api/generate` with `keep_alive: 0`) and returns `/api/llm/status`; the next question reloads it. **409** unless the provider is Ollama, **503** if Ollama can't be reached. Switching the provider away from Ollama or changing the Ollama model in `PUT /api/preferences` does the same for the previous model. |
| `PUT` | `/api/llm/anthropic-key` | Body `{key}`. Checked with Anthropic (a model listing, no tokens billed) before saving; **400** if rejected. |
| `DELETE` | `/api/llm/anthropic-key` | Removes the saved key (**204**). |
| `GET` | `/api/weather/activities?days=7–730` | Outdoor workouts with `conditions` (temp, dew point, humidity, apparent temp), `heat_penalty_pct` and `adjusted_pace_s_per_km`, plus `points` (run efficiency vs dew point), `sensitivity` and `methodology`. `enabled`/`has_home` say why it may be empty. |
| `GET` | `/api/reports/weekly?mode=&limit=1–52` | Stored reports, newest first. Demo mode builds the template for the last 4 weeks on the fly. |
| `GET` | `/api/reports/weekly/{monday}` | One report (**404** if not written yet; **422** if not a Monday). |
| `POST` | `/api/reports/weekly/{monday}/regenerate?use_model=true` | Writes or rewrites a report from your data. Live only. |

- **Grounding.** After a model answers, every number in the text is matched against the tool outputs, allowing for rounding, unit conversions (seconds → minutes/hours, metres → km, speed → pace) and 1% tolerance. Dates and years are skipped. Unsupported numbers trigger one repair turn; `grounding.verified` reports the final state.
- **Providers.** `ollama` (default, local) or `anthropic` (opt-in), chosen with the `llm_provider` preference or `LLM_PROVIDER`. Models come from `ollama_model` / `anthropic_model` or `LLM_MODEL`.
- **Weekly reports** are written after the first scheduled sync each Monday, for the week before, if that week has data. The model writes from a facts JSON and is grounded against it; if it invents numbers twice, the deterministic template is stored instead (`generator: "template"`).
- **Weather** (opt-in via the `weather_enabled` preference) syncs hourly Open-Meteo weather for the **home city**, rounded to 2 decimals, as the `weather` stream. A failure never fails a sync.
- **`SIGNAL_DEMO_ONLY=1`** turns the app into a public showcase. Every request is served from the demo athlete; writes other than `/api/ask` and `/api/ask/stream` return **403**, as do backups, logs, `/api/v1`, `/api/agent` and `/mcp`; and Claude is never used.

## Explorer

GPS tracks, tiles and maps stay in the local database and are served only on these session-guarded routes (never with the ML token). Demo mode serves synthetic routes.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/explorer?mode=` | Totals (tiles, max square, cluster, new in 7/30 days), next milestone with ETA, next-square gap, 12 weeks of new tiles, recent new-ground activities, `methodology`. |
| `GET` | `/api/explorer/tiles?mode=&since=&until=` | Every visited zoom-14 tile (`x`, `y`, `first_date`, `visits`, `cluster`, `new`), the max square and the next-square gap tiles. Tiles touching a privacy zone are left out of `tiles` and `gap.missing`; `hidden` counts them and `hidden_dates` gives only their first-visit dates, for the replay's running count (totals still include them). `targets`: `origin` (`home`, `cluster` or `tiles`), `square` (the tiles that grow the max square) and `nearest` (five closest unvisited tiles), each `{x, y, km, direction}`; never inside a zone. With `since`/`until`, only tiles touched by tracks in the period, `gap` and `targets` are `null`, and `period` has `{since, until, tiles, max_square, cluster, gps_activities, new_tiles}` (otherwise `period` is `null`). |
| `GET` | `/api/explorer/heatmap?mode=&sport=&since=&until=` | All tracks as `[lon, lat]` lines (`activity_id`, `sport`, `date`, `coords`; re-simplified to 10 m), privacy zones removed. |
| `GET` | `/api/explorer/records?mode=&since=&until=` | Personal records with a GPS route: `fastest_pace` (run ≥ 5 km), `longest_run`, `most_climbing` and `longest_<sport>` for other sports, each `{id, title, value, unit, date, activity_id, sport, name}`. Open one with the track route below. |
| `GET` | `/api/activities/{id}/track?mode=` | One track as `[lon, lat]` lines with its tile counts; **404** without a track. |
| `GET` | `/api/explorer/privacy-zones?mode=` | Privacy zones (`zone_id`, `lat`, `lon`, `radius_m`, `label`). |
| `POST` | `/api/explorer/privacy-zones` | Adds a zone (`radius_m` 100–5000). Live only. |
| `DELETE` | `/api/explorer/privacy-zones/{zone_id}` | Removes a zone. Live only. |

- Activity summaries (`/api/activities`, Today's latest activity) carry `has_track`, `new_tiles` and a `route_preview` (25 m, at most 150 points, privacy-trimmed). Today also has `explorer_latest`, the newest activity in the last 7 days that unlocked tiles. AI tools never receive coordinates.
- **Tracks** (on by default; `tracks_enabled` preference) sync as the `tracks` stream: 404 marks a track unavailable, other errors retry up to 3 times, and a 429 stops the stream until the next sync. A failure never fails a sync.

## ML service hooks (v1)

Routes marked *token* need `Authorization: Bearer <token>` and return 401 without it. The token is `ML_INGEST_TOKEN` when set; otherwise the app generates one on first start, keeps it in the database and writes it to `ml_ingest_token` next to the database (mode 0640) for the worker.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/ml/config` | *Token.* `{"enabled": bool}`: whether Forecasts is on in Settings. The worker polls it and idles while it is off. |
| `GET` | `/api/v1/journey` | *Token.* The live expedition view (as `/api/journey?mode=live`, minus the home `lat`/`lon`), so the worker can read it while the app password is on. |
| `GET` | `/api/v1/export/{daily,activities,steps,explorer}?since=&until=` | *Token.* Live rows in date order: `export_version`, `dataset`, `date_key`, `count` and `rows`. Uses the same column whitelists as the rest of the API, so no raw Garmin payloads and no GPS. `explorer` has one row per day with a GPS activity: `date`, `new_tiles`, `explored_tiles_total`, `max_square`, `gps_activities` (never tile ids or coordinates). |
| `POST` | `/api/v1/predictions` | *Token.* Stores a batch of forecasts. |
| `GET` | `/api/v1/predictions?target=&since=` | Stored predictions. |

`POST /api/v1/predictions` body:

```json
{"model": "recovery_next_day", "model_version": "2026.11.20-1", "coverage": 0.8, "baseline_skill": 0.82,
 "predictions": [{"target": "hrv_ln_rmssd", "target_date": "2026-11-21", "point": 3.9, "lo": 3.7, "hi": 4.1}]}
```

| Field | Meaning |
|---|---|
| `coverage` | Nominal coverage of `[lo, hi]`, for example 0.8 for an 80% interval. |
| `baseline_skill` | Backtest MASE against the naive baseline. |

- Values must be finite and satisfy `lo ≤ point ≤ hi`.
- A new post for the same model, target and date replaces the stored row.

## Automatic sync

While the app runs with a Garmin key configured, it syncs once a day at `SYNC_DAILY_AT`: `HH:MM` in `APP_TIMEZONE`, default `06:00`, or `off`. It uses the same incremental sync and lock as the Sync button, so a manual sync and the scheduled one never overlap.

## Derived metrics

Every derived number carries a `methodology` object (`readiness.methodology`, `load.methodology`, `forecast.methodology`, `intensity_week.methodology`, `observations_methodology`, journey `methodology`, and `load_method.methodology` for training load):

```json
{"id": "readiness", "version": "2.0", "grade": "H", "grade_label": "Signal heuristic",
 "summary": "…", "refs": ["Plews et al. 2013, Sports Med 43:773", "…"], "doc": "docs/methodology/readiness.md"}
```

Grades:

| Grade | Meaning |
|---|---|
| A | Published method, used as published |
| B | Published method, adapted, or a Garmin value passed through |
| H | Signal heuristic |

Each metric's full write-up and sources are in [docs/methodology](docs/methodology/README.md). In brief:

- **Signal readiness (0–100, grade H).** HRV is the 7-day ln(rMSSD) mean against your prior 60-day mean ± ½ SD. Resting HR is compared with the 60-day mean + ½ SD. Sleep uses Garmin's sleep score, plus sleep duration against Garmin's sleep need (or 7 h). Body Battery peak is Garmin's. The weights are 35/20/10/20/15, renormalised over the available components, and at least two are required. Components include `z` and `status` (`low`, `normal` or `high`). This is **not** Garmin Training Readiness and not medical advice.
- **Training load (grade B).** Garmin's `activityTrainingLoad` where present. Otherwise Edwards TRIMP from HR-zone time, or Banister TRIMP using your median resting HR and observed max HR, calibrated per estimator onto Garmin's scale. `load_method` exposes `rest_hr`, `max_hr` and `calibration`.
- **Load balance (grade B).** EWMA acute (7-day) and chronic (28-day) load as weekly equivalents, and their ratio, which needs 28 days. `load.form` gives Banister fitness (τ 42 d), fatigue (τ 7 d) and form. The ratio bands describe load relative to habit, not injury risk.
- **10K forecast (grade B).** Riegel scaling with b = 1.06, or a personal exponent fitted on results at two or more distances (`exponent`, `exponent_source`). The range is a leave-one-out backtest when there are 3 or more results (`band_source`). `vo2max_check` gives the Daniels–Gilbert time for Garmin's VO₂max.
- **Observations (grade B).** A change counts as meaningful only above ½ SD of your own history (`threshold`, `personal_threshold`).

## References

- Garmin's [official Personal API Python client](https://github.com/garmin/connect-personal-api-python) links the Personal API Swagger docs and implements the endpoints listed above.
- Garmin's [Personal API overview](https://developer.garmin.com/gc-developer-program/personal/personal-api/) describes the Personal API access model.
