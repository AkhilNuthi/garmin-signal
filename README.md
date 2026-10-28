# Garmin Dashboard

A local-first multisport analytics dashboard for Garmin Connect. The project combines run-specific performance estimates with training and recovery context while keeping the real Garmin account private.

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

- **Web:** React + Vite frontend; demo mode uses synthetic fixtures only.
- **API:** FastAPI backend and read-only Garmin Personal API client.
- **Storage:** SQLite on the local machine or a persistent Docker volume. Garmin API keys stay in `backend/.env` and are never included in the frontend.
- **Analytics:** Cross-sport training summaries, optional session RPE notes, rolling 7-day observations, and a cautious 10K projection grounded in logged race/time-trial results when available.

### Run locally

1. Backend: `cd backend`, create/activate a virtualenv, run `pip install -r requirements-dev.txt`, copy `.env.example` to `.env`, and start `uvicorn app.main:app --reload`.
2. Frontend: `cd frontend`, run `npm install` and `npm run dev`.
3. Open the Vite URL. Demo mode needs no API key. Configure `GARMIN_PERSONAL_API_KEY` in `backend/.env` before using My data and Sync Garmin.

For a one-container local run, use `docker compose up --build`; the service binds to 127.0.0.1 and stores SQLite in a local Docker volume.

The Personal API does not list a race-prediction endpoint, so the Garmin 10K value is entered manually in Preferences. Live race/time-trial results are stored locally. Demo mode is read-only and uses a separate synthetic fixture. The project intentionally stays single-user; do not deploy live account credentials or personal data publicly.

### Checks

- Backend: `cd backend; pytest`
- Frontend: `cd frontend; npm ci; npm run build`
- Container: `docker build -t garmin-signal .`



## Local diagnostics

The backend writes rotating JSON Lines diagnostics to `backend/logs/app.log` (1 MB per file, with five backups). Use the dashboard document icon to review recent request and Garmin sync events, filter by severity, and copy request IDs for troubleshooting. Request bodies, activity records, API keys, and access tokens are not logged. The log folder is ignored by Git.
