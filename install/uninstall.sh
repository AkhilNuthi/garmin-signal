#!/bin/sh
# Garmin Signal uninstaller for macOS and Linux.
#
#   Keep your data (re-installing brings it back):
#     curl -fsSL https://gitlab.com/nuthi.bng43/garmin_dashboard/-/raw/main/install/uninstall.sh | sh
#   Delete everything, including your data (asks you to type DELETE):
#     curl -fsSL https://gitlab.com/nuthi.bng43/garmin_dashboard/-/raw/main/install/uninstall.sh | sh -s -- --delete-data
#
# Honours GARMIN_SIGNAL_HOME and COMPOSE_PROJECT_NAME like install.sh.

set -eu

INSTALL_DIR="${GARMIN_SIGNAL_HOME:-$HOME/.garmin-signal}"
PROJECT="${COMPOSE_PROJECT_NAME:-garmin-signal}"

say() { printf '%s\n' "$*"; }
fail() { printf '\n%s\n' "$*" >&2; exit 1; }

main() {
    delete_data=0
    for arg in "$@"; do
        case "$arg" in
            --delete-data) delete_data=1 ;;
            *) fail "Unknown option: $arg (the only option is --delete-data)" ;;
        esac
    done

    command -v docker >/dev/null 2>&1 || fail "Docker is not installed, so there is nothing to remove."
    docker info >/dev/null 2>&1 || fail "Docker is not running. Start it and run this command again."

    if [ "$delete_data" = 1 ]; then
        say ""
        say "WARNING: this permanently deletes all Garmin Signal data on this computer"
        say "(synced history, journal entries, settings). It cannot be undone."
        printf 'Type DELETE to confirm: '
        # stdin is the script itself when piped from curl, so ask the terminal directly.
        answer=""
        { read -r answer < /dev/tty; } 2>/dev/null || fail "No terminal to confirm on. Nothing was removed."
        [ "$answer" = "DELETE" ] || fail "Cancelled. Nothing was removed."
    fi

    say "Stopping and removing the Garmin Signal containers (project '$PROJECT')..."
    containers=$(docker ps -aq --filter "label=com.docker.compose.project=$PROJECT")
    # shellcheck disable=SC2086 # one ID per word
    [ -z "$containers" ] || docker rm -f $containers >/dev/null
    networks=$(docker network ls -q --filter "label=com.docker.compose.project=$PROJECT")
    # shellcheck disable=SC2086
    [ -z "$networks" ] || docker network rm $networks >/dev/null || true

    if [ "$delete_data" != 1 ]; then
        say ""
        say "Garmin Signal is removed. Your data was kept; installing again brings it back."
        say "To delete the data too, run the uninstall command again with '| sh -s -- --delete-data'."
        return 0
    fi

    for volume in $(docker volume ls -q --filter "label=com.docker.compose.project=$PROJECT"); do
        docker volume rm "$volume" >/dev/null || fail "Could not delete the volume $volume."
        say "Deleted volume $volume"
    done
    rm -f "$INSTALL_DIR/docker-compose.yml" "$INSTALL_DIR/.env"
    rmdir "$INSTALL_DIR" 2>/dev/null || true
    say ""
    say "Garmin Signal and all its data are deleted."
}

main "$@"
