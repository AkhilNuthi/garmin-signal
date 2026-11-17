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
| `GET /api/settings` | Key status, preferences, schema/normalizer versions, data range and per-stream sync state. |
| `PUT /api/preferences` | Partial update of `garmin_10k_minutes`, `journey_start_date`, `stride_length_cm`; `null` clears a value. |
| `GET /api/logs?limit&level` | Recent redacted backend diagnostics, optionally filtered by severity. |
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
- `everest`: floors × 3 m
- `fun_facts`, `best_day` and a downsampled cumulative `series`

## Derived metrics

These are Signal's own heuristics, and the UI explains each one:

- **Signal readiness (0–100).** Weights are HRV 35%, sleep score 30%, resting HR 20% and Body Battery peak 15%, renormalised over whichever components are available; at least two are required.
  - HRV is compared with Garmin's balanced band, or your 30-day median when the band is missing.
  - Resting HR is compared with your 30-day median, excluding the day itself.
  - This is **not** Garmin Training Readiness, which the Personal API does not expose. It is not medical advice.
- **Training load.** Garmin's `activityTrainingLoad` where present. Otherwise a duration × (avg HR − 60) proxy, calibrated onto Garmin's scale using your own activities that have both values.
- **ACWR.** The 7-day load sum ÷ (28-day load sum ÷ 4). It needs 28 days of history. The research behind it is debated, and the UI says so.

## References

- Garmin's [official Personal API Python client](https://github.com/garmin/connect-personal-api-python) links the Personal API Swagger docs and implements the endpoints listed above.
- Garmin's [Personal API overview](https://developer.garmin.com/gc-developer-program/personal/personal-api/) describes the Personal API access model.
