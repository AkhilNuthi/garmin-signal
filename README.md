# Garmin Dashboard

A personal dashboard project for exploring Garmin data. Dashboard features and the application stack will be decided before application code is added.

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
- [ ] Choose the app framework and define the Garmin dashboard requirements.
- [x] Create a dedicated Google Cloud project: `garmin-dashboard-20261028`.
- [x] Activate the separate `garmin-dashboard` gcloud configuration for that project.
- [x] Start Docker Desktop; the local Linux engine is responding on Docker Desktop 4.97.0.
- [x] Add an initial GitLab CI pipeline for scaffold validation and Docker builds when a Dockerfile is present.
- [ ] Add billing and enable only the required Google Cloud APIs after confirming the app stack.
- [ ] Add the app-specific Dockerfile and container publishing/deployment jobs.
- [ ] Configure Artifact Registry, Cloud Run, and GitLab-to-Google Cloud identity federation.

No Garmin data connection or cloud deployment has been configured yet. The new Google Cloud project has no billing account attached.

