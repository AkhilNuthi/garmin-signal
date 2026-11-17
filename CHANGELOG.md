# Changelog

All notable changes to Garmin Signal. Versions follow [Semantic Versioning](https://semver.org/).

## [0.2.2] - 2026-11-18

### Fixed
- Image publishing in CI: `buildx` now uses a named Docker context, which Docker-in-Docker requires.

### Changed
- Multi-architecture builds compile the web app once, natively, instead of again under ARM emulation; a full two-architecture build now takes about a minute locally.

## [0.2.1] - 2026-11-18

### Added
- Published Docker image for `linux/amd64` and `linux/arm64` in the GitLab Container Registry, built by CI on every version tag.
- Docker quick start in the README: run with only `docker-compose.yml` and a `.env` file.
- `CHANGELOG.md`.

### Changed
- The container runs as a non-root user, has a health check and labels its version.
- Port (`SIGNAL_PORT`) and image version (`SIGNAL_VERSION`) are configurable in compose; logs are written to the data volume.

## [0.2.0] - 2026-11-18

### Added
- Pages: Today, Journal (calendar, day entries, year heatmap), Training, Recovery, Expedition (50M-step walk around the Earth with milestones and badges) and Settings.
- Light, dark and system themes, and a mobile tab bar.
- Versioned database migrations with automatic backups; incremental per-stream Garmin sync; lifetime step backfill; VO₂ max sync.
- Backend tests that never touch real data; frontend lint and tests; CI runs all checks.

### Fixed
- Sleep score, resting HR and stress were always empty because Garmin nests these fields.
- Nightly HRV no longer falls back to the weekly average.
- Sunday activities were missing from weekly charts in timezones ahead of UTC.

### Security
- Owner names and profile IDs are removed from stored Garmin payloads.

## [0.1.0]

- First multisport dashboard with demo mode, Garmin Personal API sync and a 10K projection.
