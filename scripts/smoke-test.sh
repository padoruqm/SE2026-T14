#!/usr/bin/env bash
# End-to-end check of a running stack, through the frontend's nginx as a browser would:
# sign in, create a throwaway project, upload a generated tile, draw a site, build it,
# read its 3D files with a byte range, export it, download the export, then delete
# everything it made.
#
#   ./scripts/smoke-test.sh [base-url]        default: http://localhost:5173
#
# SMOKE_USER / SMOKE_PASSWORD: an editor account (default editor / editor-demo, the demo
# account compose creates). Signing in ends that account's other session. Needs curl and
# python3.
set -uo pipefail

BASE=${1:-http://localhost:5173}
USER_NAME=${SMOKE_USER:-editor}
PASSWORD=${SMOKE_PASSWORD:-editor-demo}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
WORK=$(mktemp -d)
JAR="$WORK/cookies"
PROJECT=""
trap 'cleanup; rm -rf "$WORK"' EXIT

failures=0
step() { printf '%-56s' "$1"; }
pass() { printf 'PASS%s\n' "${1:+ ($1)}"; }
fail() { printf 'FAIL%s\n' "${1:+ ($1)}"; failures=$((failures + 1)); }
field() { python3 -c "import json,sys; d=json.load(sys.stdin); print($1)" 2>/dev/null; }
api() { curl -s -b "$JAR" -c "$JAR" --max-time 120 "$@"; }
code() { curl -s -o /dev/null -w '%{http_code}' -b "$JAR" -c "$JAR" --max-time 120 "$@"; }
wait_job() {
  local id=$1 state=""
  for _ in $(seq 1 300); do
    state=$(api "$BASE/api/job/$id" | field "d['state']")
    case "$state" in succeeded | failed | cancelled) break ;; esac
    sleep 1
  done
  printf '%s' "$state"
}
cleanup() {
  [ -n "$PROJECT" ] || return 0
  code -X POST "$BASE/api/projects/$PROJECT/lock" >/dev/null
  [ -n "${EXPORT:-}" ] && code -X DELETE "$BASE/api/exports/$EXPORT" >/dev/null
  code -X DELETE "$BASE/api/projects/$PROJECT" >/dev/null
  PROJECT=""
}

step "health through nginx"
[ "$(code "$BASE/health")" = 200 ] && pass || fail

step "the app and Potree are served"
type=$(curl -s -o /dev/null -w '%{http_code} %{content_type}' --max-time 30 "$BASE/potree/potree.js")
if curl -s --max-time 30 "$BASE/" | grep -qi '<div id="app"' && [ "${type%% *}" = 200 ] \
  && ! printf '%s' "$type" | grep -q html; then pass; else fail "$type"; fi

step "sign in as $USER_NAME"
status=$(code -H 'Content-Type: application/json' \
  -d "{\"username\":\"$USER_NAME\",\"password\":\"$PASSWORD\"}" "$BASE/api/auth/login")
if [ "$status" = 200 ]; then pass; else fail "HTTP $status"; exit 1; fi

step "login throttling ignores forged forwarded IPs"
rate_user="smoke-rate-limit-$(date +%s)-$$"
rate_limit_ok=1
for attempt in 1 2 3 4 5; do
  status=$(code -H 'Content-Type: application/json' \
    -H "X-Forwarded-For: 198.51.100.$attempt" \
    -d "{\"username\":\"$rate_user\",\"password\":\"wrong\"}" "$BASE/api/auth/login")
  if [ "$status" != 401 ]; then rate_limit_ok=0; break; fi
done
if [ "$rate_limit_ok" -eq 1 ]; then
  status=$(code -H 'Content-Type: application/json' -H 'X-Forwarded-For: 203.0.113.99' \
    -d "{\"username\":\"$rate_user\",\"password\":\"wrong\"}" "$BASE/api/auth/login")
else
  status="unexpected HTTP $status"
fi
[ "$status" = 429 ] && pass || fail "$status"

step "create a project and take its lock"
PROJECT=$(api -H 'Content-Type: application/json' -d '{"name":"smoke test (temporary)"}' \
  "$BASE/api/projects" | field "d['id']")
[ -n "$PROJECT" ] && [ "$(code -X POST "$BASE/api/projects/$PROJECT/lock")" = 200 ] && pass "$PROJECT" || {
  fail
  exit 1
}

python3 "$ROOT/scripts/generate-sample-las.py" --grid 120 --output "$WORK/smoke.las" >/dev/null
step "upload a tile (14 400 points)"
status=$(code -F "file=@$WORK/smoke.las;type=application/octet-stream" "$BASE/api/projects/$PROJECT/tiles")
[ "$status" = 201 ] && pass || fail "HTTP $status"

step "create a site inside the tile"
ring=$(api "$BASE/api/projects/$PROJECT/footprints" | python3 -c "
import json, sys
tile = next(f for f in json.load(sys.stdin)['features'] if f['properties']['kind'] == 'tile')
xs = [p[0] for p in tile['geometry']['coordinates'][0]]; ys = [p[1] for p in tile['geometry']['coordinates'][0]]
x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys); dx, dy = (x1 - x0) / 4, (y1 - y0) / 4
print(json.dumps([[x0 + dx, y0 + dy], [x1 - dx, y0 + dy], [x1 - dx, y1 - dy], [x0 + dx, y1 - dy]]))")
SITE=$(api -H 'Content-Type: application/json' -d "{\"name\":\"Smoke\",\"polygon\":$ring}" \
  "$BASE/api/projects/$PROJECT/sites" | field "d['id']")
[ -n "$SITE" ] && pass "$SITE" || fail

step "build the site (PDAL, PotreeConverter)"
job=$(api -X POST "$BASE/api/sites/$SITE/build" | field "d['id']")
state=$(wait_job "$job")
[ "$state" = succeeded ] && pass || fail "$state"

step "read the 3D files (metadata, a byte range)"
dataset=$(api "$BASE/api/sites/$SITE" | field "d['datasetId']")
meta=$(code "$BASE/api/pointcloud/$dataset/viewer/metadata.json")
range=$(code -H 'Range: bytes=0-99' "$BASE/api/pointcloud/$dataset/viewer/octree.bin")
[ "$meta" = 200 ] && [ "$range" = 206 ] && pass || fail "metadata $meta, range $range"

step "export LAZ and download it"
job=$(api -H 'Content-Type: application/json' -d '{"format":"laz"}' "$BASE/api/sites/$SITE/exports" | field "d['id']")
state=$(wait_job "$job")
EXPORT=$(api "$BASE/api/job/$job" | field "d['resultId']")
size=$(curl -s -b "$JAR" -o "$WORK/export.laz" -w '%{size_download}' "$BASE/api/exports/$EXPORT/download")
if [ "$state" = succeeded ] && [ "$(head -c 4 "$WORK/export.laz")" = LASF ]; then pass "$size bytes"; else fail "$state"; fi

step "delete the export and the project"
e=$(code -X DELETE "$BASE/api/exports/$EXPORT")
p=$(code -X DELETE "$BASE/api/projects/$PROJECT")
if [ "$e" = 204 ] && [ "$p" = 204 ]; then
  pass
  PROJECT=""
  EXPORT=""
else
  fail "export $e, project $p"
fi

echo
if [ "$failures" -eq 0 ]; then echo "All checks passed."; else echo "$failures check(s) failed."; fi
exit $((failures > 0))
