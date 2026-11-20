# syntax=docker/dockerfile:1.7
# Garmin Signal: one image serving the built web app and the API on a single port.

# The web bundle is identical on every CPU, so build it once on the native platform.
FROM --platform=$BUILDPLATFORM node:22-alpine3.22 AS web-build
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm AS runtime
ARG VERSION=dev
ARG REVISION=unknown
LABEL org.opencontainers.image.title="Garmin Signal" \
      org.opencontainers.image.description="Private athlete's journal and training dashboard for Garmin watches" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}" \
      org.opencontainers.image.licenses="UNLICENSED"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000 \
    GARMIN_SIGNAL_DB=/app/data/garmin_signal.sqlite3 \
    GARMIN_SIGNAL_LOG_FILE=/app/data/logs/app.log

WORKDIR /app
COPY backend/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt

# Run as an unprivileged user; /app/data is the only writable path (mount a volume there).
# Fixed gid: the ML worker joins group 10001 (docker-compose.yml) to read the token file in /app/shared.
RUN groupadd --system --gid 10001 signal \
    && useradd --system --uid 10001 --gid signal --home-dir /app --shell /usr/sbin/nologin signal \
    && mkdir -p /app/data/logs /app/shared && chown -R signal:signal /app/data /app/shared
COPY --chown=signal:signal backend/app ./app
COPY --from=web-build --chown=signal:signal /web/dist ./app/static
USER signal

VOLUME ["/app/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/api/health', timeout=4)" || exit 1

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers"]
