# Developing Garmin Signal

Garmin Signal is a single-user, local-first dashboard for a Garmin watch: one FastAPI + React image that each person runs on their own machine with their own Garmin Personal API key. End-user docs are in the [README](../README.md); the API is in [API_ENDPOINTS.md](../API_ENDPOINTS.md); the science behind every metric is in [methodology](methodology/README.md).

## Architecture

**Web** (`frontend/`): React 18 with Vite, react-router (one lazily loaded chunk per page), TanStack Query for caching and invalidation, CSS Modules on top of design tokens (`src/styles`), and hand-rolled SVG charts (`src/components/charts`). Chart colours use a colour-vision-deficiency (CVD)-validated categorical palette, with a separate set of steps per theme.

- `/welcome`: first-run onboarding (Garmin key → timezone/sync time/watch start date → background first sync with progress). Shown when no key is configured and the user hasn't picked a data mode.
- `AuthGate`: the lock screen when the optional app password is on. Any 401 from `/api/*` (outside `/api/auth/`) fires `signal:auth-required`.

**API** (`backend/app/`), layered:

| Path | Contents |
| --- | --- |
| `api/` | Routers and schemas |
| `services/` | Pure domain logic: normalisation, sync (+ background progress), training, recovery, journey, journal, achievements, today, backup/restore, update check |
| `repository.py` | All SQL |
| `migrations.py` | Versioned schema (`PRAGMA user_version`) with automatic backups before upgrades |
| `settings_store.py` | Settings changeable in the app, each overridable by an env var; secrets (Garmin key, password hash, session key, ML token) |
| `auth.py` | Optional password: scrypt hash, HMAC-signed session cookie, login backoff, middleware |
| `scheduler.py` | Daily sync loop; re-plans when the sync time or timezone changes |
| `garmin.py` | Read-only Personal API client with retry and backoff |
| `demo.py` | A deterministic synthetic athlete |

**Storage:** SQLite on the local machine or in the `garmin-data` Docker volume.

- **Secrets:** the Garmin key, password hash, session signing key and ML token live in the `secrets` table (schema v6). They are never returned by the API and are stripped from downloaded backups.
- **Raw payloads:** these are stored so derived columns can be re-computed without a resync. Owner and profile identifiers are stripped before storage.

**Forecasts** come from the separate [garmin-signal-ml](https://gitlab.com/nuthi.bng43/garmin-signal-ml) worker. It reads `/api/v1/export/*` and `/api/v1/journey`, and posts to `/api/v1/predictions` with a bearer token. The app generates that token and writes it to `SIGNAL_SHARED_DIR`, which compose mounts read-only into the worker as the small `garmin-shared` volume. The worker never sees the database. It polls `/api/v1/ml/config` and idles until **Forecasts** is switched on in Settings.

## Run from source

1. Backend:
   - `cd backend` and create/activate a virtualenv.
   - Run `pip install -r requirements-dev.txt`.
   - Start `uvicorn app.main:app`. On a OneDrive-synced folder, avoid `--reload`: the reloader leaves orphan workers holding the port.
2. Frontend: `cd frontend`, run `npm install` and `npm run dev`. If the API runs on another port, set `SIGNAL_API_URL` (for example `http://127.0.0.1:8765`) before `npm run dev`.
3. Open the Vite URL. Onboarding asks for a Garmin key, or you can choose demo data. A `backend/.env` is optional (copy `backend/.env.example`).

## Configuration

Everything is configured in the app. Each of these environment variables (in `backend/.env` or the compose `.env`) overrides its in-app setting, and the UI then shows the setting as locked.

| Variable | Purpose |
| --- | --- |
| `GARMIN_PERSONAL_API_KEY` | Garmin key; a key entered in onboarding/Settings overrides it |
| `APP_TIMEZONE` | IANA zone that decides "today" (otherwise the browser's zone, saved during onboarding) |
| `SYNC_DAILY_AT` | Daily sync time `HH:MM` or `off` (default 06:00) |
| `SIGNAL_UPDATE_CHECK` | `off` disables the GitLab version check |
| `ML_INGEST_TOKEN` | Fixed worker token (otherwise generated) |
| `SIGNAL_SHARED_DIR` | Where the worker token file is written (compose sets `/app/shared`) |
| `SIGNAL_RESET_PASSWORD` | `1` clears the app password at startup |
| `GARMIN_SIGNAL_DB`, `GARMIN_API_BASE` | Database path; Garmin API base URL |

## Docker

`docker-compose.yml` works on its own, with no checkout needed; the installers in `install/` download just that file. In a source checkout, `docker-compose.override.yml` adds `build: .`, so `docker compose up -d --build` builds from source.

- **One image serves everything:** web and API on one port, running as a non-root user (uid/gid 10001), with a health check. Images are multi-arch (`linux/amd64`, `linux/arm64`).
- **Volumes:**
  - `garmin-data` holds the database, migration backups and logs.
  - `garmin-shared` holds only the ML token.
  - `garmin-ml` holds the worker's models and MLflow store.
- **MLflow UI:** `docker compose --profile mlflow up -d` adds it on port 5000.
- **Ports:** the compose file binds to `127.0.0.1` only.

| Task | Command |
| --- | --- |
| Upgrade | `docker compose pull && docker compose up -d` (or re-run the installer) |
| Pin a release | `SIGNAL_VERSION=0.7.0` / `SIGNAL_ML_VERSION=…` in `.env` |
| Build from source | `docker compose up -d --build` |

The installers use the compose project name `garmin-signal`, so their volume is `garmin-signal_garmin-data`. A stack started by hand from another folder uses `<folder>_garmin-data` instead. To carry data across, use **Settings → Backup & updates**.

### Upgrading from v0.1

On first start the backend:

- Copies the database to `data/backups/`, keeping the last five copies, and migrates it.
- Re-derives every column from the stored raw Garmin JSON.
- Removes stored owner names and profile IDs.

A full resync from Settings is recommended once. The Personal API has no race-prediction endpoint, so the Garmin 10K value is entered manually.

## Checks and CI

- Backend: `cd backend; ruff check .; pytest` (tests use temporary databases and never touch `backend/data` or the network)
- Frontend: `cd frontend; npm ci; npm run lint; npm test; npm run build`
- Container: `docker build -t garmin-signal .`

GitLab CI runs all three on every branch, on a self-hosted runner. Pushing a version tag (`v1.2.3`) publishes the multi-architecture image to the GitLab Container Registry as `:1.2.3` and `:latest`.

Branching: one `feature/*` / `fix/*` / `chore/*` branch per change, merged `--no-ff` into `release/x.y.z`, which merges into `main` and is tagged.

## Diagnostics

The backend writes rotating JSON Lines logs to `logs/app.log` next to the code, or in the data volume (1 MB per file, five backups). Request bodies, activity records, API keys, passwords and tokens are never logged. Route templates are logged, never concrete paths.

## Hosting

The app is designed for one person on a trusted machine. The optional password protects a LAN or shared computer, but it is not hardening for the public internet.

Before exposing it, put an authenticating proxy in front and keep the SQLite volume persistent and backed up. The planned path is Cloud Run behind Identity-Aware Proxy (GCP project `garmin-dashboard-20261028`), with Litestream replication to Cloud Storage and GitLab OIDC → Workload Identity Federation for deploys. A home machine reachable only through Tailscale also works.
