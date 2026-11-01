# API endpoints used by Garmin Signal

This inventory covers the Garmin Connect Personal API calls made by the backend and the local HTTP API called by the frontend.

## Garmin Connect Personal API

| Method and endpoint | One-line description |
| --- | --- |
| `POST /personalapitoken-service/personal-api/personal-api-key/token` | Exchanges the Garmin Personal API key for a bearer access token. |
| `GET /activitylist-service/activities/search/activities?start&limit&startDate&endDate` | Lists activities in the requested inclusive date range using offset pagination. |
| `GET /sleep-service/sleep/dailySleepSummariesByDate?startDate&endDate` | Retrieves daily sleep summaries for a date range. |
| `GET /hrv-service/hrv/daily/{startDate}/{endDate}` | Retrieves daily HRV summaries for a date range. |
| `GET /usersummary-service/v2/dailysummaries?startDate&endDate` | Retrieves daily user summaries for a date range. |
| `GET /wellness-service/wellness/bodyBattery/reports/daily?startDate&endDate` | Retrieves daily Body Battery report data for a date range. |

Garmin base URL: `https://personal.connectapi.garmin.com` (configurable with `GARMIN_API_BASE`). Data calls use a bearer token; a 401 triggers one token refresh and retry.

## Local Garmin Signal API

| Method and route | One-line description |
| --- | --- |
| `GET /api/health` | Reports whether the local backend is responding. |
| `GET /api/settings` | Returns whether a Garmin key is configured and the saved 10K comparison value. |
| `GET /api/logs?limit&level` | Returns recent redacted backend diagnostics, optionally filtered by severity. |
| `PUT /api/preferences` | Saves or clears the user's Garmin 10K comparison value. |
| `GET /api/dashboard?mode&days&sport` | Returns dashboard summaries from demo fixtures or locally stored live data. |
| `GET /api/activities?mode&days&sport` | Returns recent activities from demo fixtures or locally stored live data. |
| `POST /api/sync` | Fetches Garmin activities and wellness summaries, then upserts them into local SQLite storage. |
| `PUT /api/activities/{activity_id}/note?mode` | Saves an RPE and note for a locally stored live activity. |
| `GET /api/results?mode` | Returns locally stored race and time-trial results or demo fixtures. |
| `POST /api/results?mode` | Saves a race or time-trial result locally. |

## References

- Garmin's [official Personal API Python client](https://github.com/garmin/connect-personal-api-python) links the Personal API Swagger docs and implements the token, activity search, sleep summary, HRV summary, and daily summary calls.
- The activity search signature and query parameters are listed in its [endpoint reference](https://github.com/garmin/connect-personal-api-python/blob/main/README.md).
- Garmin's [Personal API overview](https://developer.garmin.com/gc-developer-program/personal/personal-api/) describes the Personal API access model.
