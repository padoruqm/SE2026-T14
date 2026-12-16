#!/usr/bin/env bash
# Back up a running compose deployment: the database (an online SQLite backup) and the
# MinIO bucket's volume, into <destination>/pce-<timestamp>/.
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

docker compose exec -T backend python - <<'PY'
import os
import sqlite3

root = os.environ.get("APP_STORAGE_ROOT", "/var/lib/point-cloud-explorer")
source = sqlite3.connect(os.environ.get("APP_DB_PATH") or f"{root}/app.db")
copy = sqlite3.connect("/tmp/app-backup.db")
source.backup(copy)
copy.close()
PY
docker compose cp backend:/tmp/app-backup.db "$target/app.db"
docker compose exec -T backend rm -f /tmp/app-backup.db

# The bucket as MinIO stores it on its volume (read-only mount, so nothing changes).
docker run --rm -v "${project}_object-data:/data:ro" -v "$target:/backup" \
  debian:bookworm-slim tar -C /data -czf /backup/object-data.tar.gz .

du -sh "$target"/*
printf 'Backup written to %s\n' "$target"
