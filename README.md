# Garmin Dashboard

A local-first multisport analytics dashboard for Garmin Connect. The project combines run-specific performance estimates with training and recovery context while keeping the real Garmin account private.

## Install (one line)

Needs [Docker Desktop](https://www.docker.com/products/docker-desktop/) installed and running. No clone, build or key file needed; you connect your Garmin account in the browser.

- **Windows** (PowerShell): `irm https://gitlab.com/nuthi.bng43/garmin_dashboard/-/raw/main/install/install.ps1 | iex`
- **macOS / Linux**: `curl -fsSL https://gitlab.com/nuthi.bng43/garmin_dashboard/-/raw/main/install/install.sh | sh`

It installs into `%LOCALAPPDATA%\GarminSignal` or `~/.garmin-signal`, picks a free port (8000-8010) and opens the app. Run the same command again to upgrade; your data is kept. To uninstall, use `install/uninstall.ps1` or `install/uninstall.sh` (data is only deleted with `-DeleteData` / `--delete-data`).

## Planned setup

- **Source control:** GitLab; this local repository will use the GitLab project as `origin` once its URL is available.
- **Editor:** Visual Studio Code with GitLab Workflow for repository and CI/CD integration.
- **Containers:** Docker for local development and a portable production image.
- **Cloud:** Google Cloud. The dedicated project is `garmin-dashboard-20261028`; the intended runtime is Cloud Run, with Artifact Registry for container images.
- **CI/CD:** GitLab CI/CD to validate the project, build and publish the container, and deploy to Cloud Run.
- **Cloud authentication:** GitLab OIDC with Google Cloud Workload Identity Federation, using short-lived credentials rather than a long-lived service-account key.

## Setup status

- [x] Standalone project folder created at `Documents/Garmin`.
- [x] Fresh local Git repository initialized on `main`.
- [x] GitLab for VS Code installed and recommended for this workspace.
- [ ] Configure the GitLab project URL as this repository's `origin` remote.
- [x] Choose the app framework and define the Garmin dashboard requirements.
- [x] Create a dedicated Google Cloud project: `garmin-dashboard-20261028`.
- [x] Activate the separate `garmin-dashboard` gcloud configuration for that project.
- [x] Start Docker Desktop; the local Linux engine is responding on Docker Desktop 4.97.0.
- [x] Add an initial GitLab CI pipeline for scaffold validation and Docker builds when a Dockerfile is present.
- [ ] Add billing and enable only the required Google Cloud APIs after confirming the app stack.
- [x] Add the app Dockerfile for local/container validation. Publishing and deployment remain pending.
- [ ] Configure Artifact Registry, Cloud Run, and GitLab-to-Google Cloud identity federation.

No Garmin data connection or cloud deployment has been configured yet. The new Google Cloud project has no billing account attached.
## Application

Garmin Signal v0.4 is a private athlete's journal and dashboard for a Garmin watch (built around a Forerunner 265).

| Page | What it shows |
| --- | --- |
| **Today** | Signal readiness, steps vs goal, Body Battery, last night's sleep stages, weekly intensity minutes, streaks, the week at a glance, the latest session and what changed vs last week. |
| **Journal** | A paper-notebook month calendar with sport icons, step-goal bars, PR trophies and mood marks. Overlays show training, steps, sleep or mood. Each day opens a page with activities, a wellness snapshot and a journal entry (mood, energy, tags, notes). Below sits a year heatmap. |
| **Training** | Weekly volume by sport, acute vs chronic load (ACWR), HR-zone distribution, sport mix, training-effect focus, VO₂ max, personal records, the 10K reality check and a searchable activity log with RPE notes. |
| **Recovery** | How readiness is built, plus nightly HRV within Garmin's baseline band, sleep stages per night, resting HR vs its baseline, Body Battery ranges and stress. |
| **Expedition** | Lifetime steps as a walk around the Earth on an interactive globe (drag to spin) that draws your real route from home. Set a home city and your city, state and country perimeters become milestones, and "As far as…" names real cities you could have walked to. Without a home city, the walk is measured in steps (50M). Milestone badges at 1M (First million), 5M (City explorer), 10M (Continental traveller), 25M (Halfway legend) and 50M (Around the world), with ETAs. Also shows distance landmarks, Everest via stairs and a trophy cabinet of computed badges. |
| **Settings** | Garmin connection, per-stream sync status, full resync, the watch start date (which triggers the step backfill), stride override, theme and privacy details. |

Light, dark and system themes are available. The Journal, Recovery and Expedition pages each have their own themed look.

Forecasts come from the separate [garmin-signal-ml](../garmin-signal-ml) service. It starts with `docker compose up -d` but stays idle until you turn on **Forecasts (beta)** in Settings; there is nothing to configure. It backtests every candidate on your own history and shows a model only when it clearly beats a simple baseline.

Every derived number has a **Method** chip that shows how it is calculated, its evidence grade and its sources. The full write-ups, with formulas, assumptions and limitations, are in [docs/methodology](docs/methodology/README.md).

### Architecture

**Web** (`frontend/`): React 18 with Vite, react-router (one lazily loaded chunk per page), TanStack Query for caching and invalidation, CSS Modules on top of design tokens (`src/styles`), and hand-rolled SVG charts (`src/components/charts`). Chart colours use a colour-vision-deficiency (CVD)-validated categorical palette, with a separate set of steps for each theme.

**API** (`backend/app/`), layered:

| Path | Contents |
| --- | --- |
| `api/` | Routers and schemas |
| `services/` | Pure domain logic: normalisation, sync, training, recovery, journey, journal, achievements, today |
| `repository.py` | All SQL |
| `migrations.py` | Versioned schema with automatic backups |
| `garmin.py` | Read-only Personal API client with retry and backoff |
| `demo.py` | A deterministic synthetic athlete |

**Storage:** SQLite on the local machine or a persistent Docker volume.
- Garmin API keys stay in `backend/.env` and are never sent to the frontend.
- Raw payloads are stored so derived columns can be re-computed without a resync.
- Owner and profile identifiers are stripped before storage.

See [API_ENDPOINTS.md](API_ENDPOINTS.md) for every Garmin and local endpoint, and for how the derived metrics are calculated.

### Run locally

1. Backend: `cd backend`, create/activate a virtualenv, run `pip install -r requirements-dev.txt`, copy `.env.example` to `.env`, and start `uvicorn app.main:app --reload`.
2. Frontend: `cd frontend`, run `npm install` and `npm run dev`. If the API runs on another port, set `SIGNAL_API_URL` (for example `http://127.0.0.1:8765`) before `npm run dev`.
3. Open the Vite URL. Demo mode needs no API key. Configure `GARMIN_PERSONAL_API_KEY` in `backend/.env`, press **Sync**, then set your watch start date in **Settings** to build the Expedition.

### Run with Docker

No source checkout or build is needed. Each person runs their own copy with their own Garmin key, and data never leaves their machine.

1. Download [`docker-compose.yml`](docker-compose.yml) into an empty folder.
2. Create a `.env` file next to it:

   ```env
   GARMIN_PERSONAL_API_KEY=your-personal-api-key
   APP_TIMEZONE=Asia/Kolkata   # your IANA timezone, so "today" matches your watch
   SIGNAL_PORT=8000            # optional: change if 8000 is taken
   ```

3. Run `docker compose up -d`, then open <http://localhost:8000>.
4. Press **Sync**, then set your watch start date in **Settings** to build the Expedition.

What the image does:

- **One container serves everything.** The web app and the API run from a single image on one port, as a non-root user, with a built-in health check.
- **Your data is kept safe.** It lives in the `garmin-data` volume, with automatic backups before upgrades. Logs are written to that volume and to `docker logs`.
- **It runs on most machines.** Images are published for `linux/amd64` and `linux/arm64`, so it works on Intel/AMD PCs, Apple Silicon Macs and Raspberry Pi.
- **Forecasts are one switch away.** A second container, `garmin-signal-ml`, waits until you turn on Forecasts in Settings. It finds the app's token on the shared volume (read-only), so you don't set any secret. `docker compose --profile mlflow up -d` adds the MLflow UI on port 5000.

| Task | Command |
| --- | --- |
| Upgrade to the latest release | `docker compose pull && docker compose up -d` |
| Pin a release | Set `SIGNAL_VERSION=0.2.1` in `.env` |
| Build from this source checkout instead | `docker compose up -d --build` (uses `docker-compose.override.yml`, which only exists in the checkout) |
| Back up your data | `docker run --rm -v <folder>_garmin-data:/data -v "$PWD":/out alpine tar czf /out/garmin-signal-backup.tgz -C /data .` |

The compose file binds to `127.0.0.1` only. Don't expose it to the internet as it is: the app has no login yet. See [the hosting notes](#hosting).

### Upgrading from v0.1

On first start, the backend handles the upgrade itself:

- It copies the database to `backend/data/backups/` (the last five backups are kept), then applies schema migrations.
- It re-derives every column from the stored raw Garmin JSON. This fills sleep score, resting HR, stress, steps, sleep stages, HRV status, training load, HR zones and more for data you have already synced.
- It removes stored owner names and profile IDs.

A full resync from **Settings → Full resync** is recommended once, so older days get the cleaner per-source storage format.

The Personal API does not list a race-prediction endpoint, so the Garmin 10K value is entered manually. The project intentionally stays single-user: do not deploy live account credentials or personal data publicly.

### Checks

- Backend: `cd backend; ruff check app tests; pytest` (tests use temporary databases and never touch `backend/data`)
- Frontend: `cd frontend; npm ci; npm run lint; npm test; npm run build`
- Container: `docker build -t garmin-signal .`

GitLab CI runs all three on every branch. Pushing a version tag (`v1.2.3`) publishes the multi-architecture image to the GitLab Container Registry as `:1.2.3` and `:latest`.

### Hosting

The app is designed for one person on a trusted machine. Before hosting it anywhere reachable from the internet, put an authenticating proxy in front of it and make sure the SQLite volume is persistent and backed up. The recommended path is Cloud Run behind Identity-Aware Proxy, with Litestream replication to Cloud Storage; a home machine reachable only through Tailscale also works.

## Local diagnostics

The backend writes rotating JSON Lines diagnostics to `backend/logs/app.log` (1 MB per file, with five backups). Request bodies, activity records, API keys, and access tokens are not logged. Logs remain in the backend and are not shown in the dashboard. The log folder is ignored by Git.
