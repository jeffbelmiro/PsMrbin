#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
    cat <<'HELP'
Usage: bash scripts/docker-clean-start.sh --purge [-p PROJECT] [-f FILE ...]

Deletes this Compose project's containers, networks, orphan containers and volumes,
including ALL active Timebin pastes. Then builds without cache and starts the stack.
External volumes, external networks and host secret files are not removed.
Default project: COMPOSE_PROJECT_NAME, otherwise psmrbin.
Compose files and .env are resolved from the repository root; COMPOSE_FILE is supported.
Use the SAME project name and Compose files as the existing deployment.
HELP
}

project="${COMPOSE_PROJECT_NAME:-psmrbin}"
purge=false
files=()
while (($#)); do
    case "$1" in
        --purge) purge=true; shift ;;
        -p|--project-name)
            if (($# < 2)); then usage >&2; exit 2; fi
            project="$2"; shift 2 ;;
        -f|--file)
            if (($# < 2)); then usage >&2; exit 2; fi
            files+=(-f "$2"); shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done
if [[ "$purge" != true || ! "$project" =~ ^[a-z0-9][a-z0-9_-]*$ ]]; then
    usage >&2
    exit 2
fi

repo_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd -- "$repo_dir"
compose=(docker compose --project-directory "$repo_dir" --project-name "$project" "${files[@]}")
stage=preflight
trap 'printf "Clean start failed during %s. Stopped; check the Docker error above.\n" "$stage" >&2' ERR

# Validate the daemon and Compose configuration BEFORE deleting data.
docker info --format '{{.ServerVersion}}' >/dev/null
"${compose[@]}" config --quiet
printf 'Purging Compose project %s: all active pastes will be deleted.\n' "$project"
stage=cleanup
"${compose[@]}" down --remove-orphans --volumes

# Never run system/network/volume/builder prune or mount the Docker socket in the app.
stage=pull
"${compose[@]}" pull redis
stage=build
"${compose[@]}" build --pull --no-cache web
stage=start
"${compose[@]}" up -d --no-build --force-recreate --renew-anon-volumes --wait --wait-timeout 180
"${compose[@]}" ps
printf 'Clean start completed for %s.\n' "$project"
