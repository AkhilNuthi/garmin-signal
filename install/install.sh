#!/bin/sh
# Garmin Signal installer for macOS and Linux.
#
#   curl -fsSL https://gitlab.com/nuthi.bng43/garmin_dashboard/-/raw/main/install/install.sh | sh
#
# Re-run the same command to upgrade. Your data stays in the "garmin-data" Docker volume.
#
# Optional environment variables:
#   GARMIN_SIGNAL_HOME         install folder (default: ~/.garmin-signal)
#   GARMIN_SIGNAL_REF          git branch or tag to download the compose file from (default: main)
#   GARMIN_SIGNAL_COMPOSE_URL  full URL or local path of the compose file (overrides GARMIN_SIGNAL_REF)
#   COMPOSE_PROJECT_NAME       Docker Compose project name (default: garmin-signal)
#   GARMIN_SIGNAL_NO_BROWSER   set to 1 to skip opening the browser

set -eu

REPO_RAW="https://gitlab.com/nuthi.bng43/garmin_dashboard/-/raw"
REF="${GARMIN_SIGNAL_REF:-main}"
COMPOSE_URL="${GARMIN_SIGNAL_COMPOSE_URL:-$REPO_RAW/$REF/docker-compose.yml}"
INSTALL_DIR="${GARMIN_SIGNAL_HOME:-$HOME/.garmin-signal}"
PROJECT="${COMPOSE_PROJECT_NAME:-garmin-signal}"

say() { printf '%s\n' "$*"; }
fail() { printf '\n%s\n' "$*" >&2; exit 1; }

# A port is busy if something accepts TCP connections on it, whatever it answers.
port_free() {
    connects=$(curl -s -o /dev/null -w '%{num_connects}' --connect-timeout 1 --max-time 2 "http://127.0.0.1:$1/" || true)
    [ "$connects" = "0" ]
}

main() {
    say ""
    say "Garmin Signal installer"

    # 1. Docker
    docker_help="Install Docker Desktop from https://www.docker.com/products/docker-desktop/ (on Linux you can also use Docker Engine with the compose plugin: https://docs.docker.com/engine/install/), start it, then run this command again."
    command -v curl >/dev/null 2>&1 || fail "This installer needs curl. Install it and run this command again."
    command -v docker >/dev/null 2>&1 || fail "Docker is not installed.
$docker_help"
    docker info >/dev/null 2>&1 || fail "Docker is installed but not running (or you lack permission to use it).
Start Docker Desktop (or on Linux: sudo systemctl start docker, and make sure your user is in the docker group), then run this command again.
No Docker yet? $docker_help"
    docker compose version >/dev/null 2>&1 || fail "Your Docker has no 'docker compose' command. Update Docker Desktop, or on Linux install the docker-compose-plugin package."

    # 2. Install folder, compose file and .env
    mkdir -p "$INSTALL_DIR"
    say "Installing into $INSTALL_DIR"
    tmp="$INSTALL_DIR/docker-compose.yml.download"
    if [ -f "$COMPOSE_URL" ]; then
        cp "$COMPOSE_URL" "$tmp"
    elif ! curl -fsSL "$COMPOSE_URL" -o "$tmp"; then
        rm -f "$tmp"
        fail "Could not download $COMPOSE_URL"
    fi
    mv "$tmp" "$INSTALL_DIR/docker-compose.yml"
    [ -e "$INSTALL_DIR/.env" ] || : > "$INSTALL_DIR/.env"
    cd "$INSTALL_DIR"

    # 3. Port: respect SIGNAL_PORT in .env, otherwise pick a free one and remember it
    port=$(sed -n 's/^[[:space:]]*\(export[[:space:]]\{1,\}\)\{0,1\}SIGNAL_PORT[[:space:]]*=[[:space:]]*["'\'']\{0,1\}\([0-9]\{1,\}\).*/\2/p' .env | tail -n 1)
    if [ -z "$port" ]; then
        # On an upgrade our own container may hold the port: free it first so it is detected as available.
        docker compose -p "$PROJECT" stop >/dev/null 2>&1 || true
        for candidate in 8000 8001 8002 8003 8004 8005 8006 8007 8008 8009 8010; do
            if port_free "$candidate"; then port=$candidate; break; fi
            say "Port $candidate is in use."
        done
        [ -n "$port" ] || fail "Ports 8000-8010 are all in use. Add a free port to $INSTALL_DIR/.env (for example SIGNAL_PORT=8123) and run this command again."
        if [ -n "$(tail -c 1 .env)" ]; then echo >> .env; fi   # .env lacks a final newline
        echo "SIGNAL_PORT=$port" >> .env
    fi

    # 4. Pull and (re)start
    say "Downloading the latest Garmin Signal image..."
    docker compose -p "$PROJECT" pull || fail "Downloading the image failed. Check your internet connection and run this command again."
    say "Starting Garmin Signal..."
    docker compose -p "$PROJECT" up -d --remove-orphans || fail "Starting the container failed. If the port is taken, change SIGNAL_PORT in $INSTALL_DIR/.env and run this command again."

    # 5. Wait for the health check
    url="http://localhost:$port"
    printf 'Waiting for Garmin Signal to start '
    i=0
    until curl -fs -o /dev/null --max-time 3 "http://127.0.0.1:$port/api/health"; do
        i=$((i + 1))
        [ "$i" -lt 45 ] || fail "Garmin Signal did not answer at $url within 90 seconds.
See what happened with:  cd \"$INSTALL_DIR\" && docker compose -p $PROJECT logs"
        printf '.'
        sleep 2
    done
    say ""

    if [ "${GARMIN_SIGNAL_NO_BROWSER:-}" != "1" ]; then
        if command -v open >/dev/null 2>&1 && [ "$(uname -s)" = "Darwin" ]; then
            open "$url" >/dev/null 2>&1 || true
        elif command -v xdg-open >/dev/null 2>&1 && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
            xdg-open "$url" >/dev/null 2>&1 || true
        fi
    fi

    raw="$REPO_RAW/$REF/install"
    say ""
    say "Garmin Signal is running at $url"
    say ""
    say "Next steps:"
    say "  Open        $url  and connect your Garmin account there."
    say "  Stop        cd \"$INSTALL_DIR\" && docker compose -p $PROJECT stop"
    say "  Start       cd \"$INSTALL_DIR\" && docker compose -p $PROJECT start"
    say "  Upgrade     run the install command again (your data is kept)."
    say "  Uninstall   curl -fsSL $raw/uninstall.sh | sh"
    say "              Keeps your data. Add '-s -- --delete-data' after 'sh' to also delete it; that cannot be undone."
}

main "$@"
