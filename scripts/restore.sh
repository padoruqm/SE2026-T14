#!/usr/bin/env bash
# Restore a backup made by scripts/backup.sh into this compose deployment: the database
# and the MinIO bucket's volume. Everything stored since the backup is replaced.
#
#   ./scripts/restore.sh ~/pce-backups/pce-20261203-003956
#
# The stack is stopped while the volumes are rewritten and started again afterwards.
# Local caches of tiles and uploads are kept; they are fetched again from the bucket
# when they do not match it.
set -euo pipefail

source=${1:?usage: restore.sh <backup directory made by backup.sh>}
source="$(cd "$source" && pwd)"
project=${COMPOSE_PROJECT_NAME:-se2026-t14}
[ -f "$source/app.db" ] || { echo "No app.db in $source" >&2; exit 1; }
[ -f "$source/object-data.tar.gz" ] || { echo "No object-data.tar.gz in $source" >&2; exit 1; }
cd "$(dirname "$0")/.."

if [ "${RESTORE_YES:-}" != 1 ]; then
  printf 'Replace the data of compose project "%s" with %s? [y/N] ' "$project" "$source"
  read -r answer
  [ "$answer" = y ] || [ "$answer" = Y ] || { echo "Cancelled."; exit 1; }
fi

docker compose stop backend frontend minio

# The bucket: MinIO runs as uid 65532 in its image.
docker run --rm -v "${project}_object-data:/data" -v "$source:/backup:ro" debian:bookworm-slim \
  sh -c 'find /data -mindepth 1 -delete && tar -C /data -xzf /backup/object-data.tar.gz && chown -R 65532:65532 /data'

# The database: the backend runs as uid 999 (user app); WAL files of the old database go.
docker run --rm -v "${project}_point-cloud-data:/data" -v "$source:/backup:ro" debian:bookworm-slim \
  sh -c 'rm -f /data/app.db-wal /data/app.db-shm && cp /backup/app.db /data/app.db && chown 999:999 /data/app.db'

docker compose up -d
printf 'Restored %s\n' "$source"
