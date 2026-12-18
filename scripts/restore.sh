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

# Validate both inputs before stopping services or changing either volume.
docker run --rm -v "$source:/backup:ro" debian:bookworm-slim \
  sh -ec 'tar -tzf /backup/object-data.tar.gz >/dev/null'
docker compose run --rm --no-deps -T --user 0:0 -v "$source:/backup:ro" backend python -c '
import sqlite3
db = sqlite3.connect("file:/backup/app.db?mode=ro&immutable=1", uri=True)
result = db.execute("PRAGMA quick_check").fetchone()[0]
db.close()
if result != "ok":
    raise SystemExit(f"Backup database integrity check failed: {result}")
'

if [ "${RESTORE_YES:-}" != 1 ]; then
  printf 'Replace the data of compose project "%s" with %s? [y/N] ' "$project" "$source"
  read -r answer
  [ "$answer" = y ] || [ "$answer" = Y ] || { echo "Cancelled."; exit 1; }
fi

stack_stopped=0
restart_stack() {
  local status=$?
  trap - EXIT
  if [ "$stack_stopped" -eq 1 ]; then
    if [ "$status" -ne 0 ]; then
      printf 'ERROR: restore failed; restarting the stack. Verify restored data before use.\n' >&2
    fi
    if ! docker compose up -d; then
      printf 'ERROR: could not restart the compose stack after restore.\n' >&2
      [ "$status" -ne 0 ] || status=1
    fi
  fi
  exit "$status"
}
trap restart_stack EXIT

stack_stopped=1
docker compose stop backend frontend minio

# The bucket: MinIO runs as uid 65532 in its image.
docker run --rm -v "${project}_object-data:/data" -v "$source:/backup:ro" debian:bookworm-slim \
  sh -c 'find /data -mindepth 1 -delete && tar -C /data -xzf /backup/object-data.tar.gz && chown -R 65532:65532 /data'

# The backend runs as uid 999 (user app); replace the database after removing old WAL files.
docker compose run --rm --no-deps -T --user 0:0 -v "$source:/backup:ro" backend python -c '
import os
import shutil
from pathlib import Path

root = Path(os.environ.get("APP_STORAGE_ROOT", "/var/lib/point-cloud-explorer"))
database = Path(os.environ.get("APP_DB_PATH") or root / "app.db")
database.parent.mkdir(parents=True, exist_ok=True)
for suffix in ("-wal", "-shm"):
    Path(f"{database}{suffix}").unlink(missing_ok=True)
replacement = database.with_name(f"{database.name}.restore")
shutil.copy2("/backup/app.db", replacement)
os.chown(replacement, 999, 999)
os.replace(replacement, database)
'

docker compose up -d
stack_stopped=0
printf 'Restored %s\n' "$source"
