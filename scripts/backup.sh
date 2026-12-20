#!/usr/bin/env bash
# Back up a compose deployment into <destination>/pce-<timestamp>/.
# The stack is stopped briefly so SQLite and MinIO are captured at one consistent point.
#
#   ./scripts/backup.sh ~/pce-backups
#
# Restore with scripts/restore.sh.
set -euo pipefail

destination=${1:?usage: backup.sh <destination directory>}
project=${COMPOSE_PROJECT_NAME:-se2026-t14}
stamp=$(date +%Y%m%d-%H%M%S)
target="$(mkdir -p "$destination" && cd "$destination" && pwd)/pce-$stamp"
mkdir -p "$target"
cd "$(dirname "$0")/.."

stack_stopped=0
resume_stack() {
  local status=$?
  trap - EXIT
  if [ "$stack_stopped" -eq 1 ]; then
    if ! docker compose up -d; then
      printf 'ERROR: could not restart the compose stack after backup.\n' >&2
      [ "$status" -ne 0 ] || status=1
    fi
  fi
  exit "$status"
}
trap resume_stack EXIT

stack_stopped=1
docker compose stop backend frontend minio

docker compose run --rm --no-deps -T --user 0:0 -v "$target:/backup" backend python - <<'PY'
import os
import sqlite3

root = os.environ.get("APP_STORAGE_ROOT", "/var/lib/point-cloud-explorer")
source = sqlite3.connect(os.environ.get("APP_DB_PATH") or f"{root}/app.db")
copy = sqlite3.connect("/backup/app.db")
source.backup(copy)
copy.close()
source.close()
PY

# MinIO is stopped too, so this is a consistent volume snapshot rather than a live tar.
docker run --rm -v "${project}_object-data:/data:ro" -v "$target:/backup" \
  debian:bookworm-slim tar -C /data -czf /backup/object-data.tar.gz .

du -sh "$target"/*
docker compose up -d
stack_stopped=0
printf 'Backup written to %s\n' "$target"
