"""Build a footprints fixture from real LAS/LAZ files by asking a running backend.

Usage:
    python scripts/generate-footprint-fixture.py <tiles-dir> <output.json> [--api URL]

Uploads every .las/.laz found under <tiles-dir> (recursively, in name order) to a
throwaway project, writes the `GET /api/projects/{id}/footprints` answer as the fixture,
then deletes the project. The shapes (tiles, layers, overlaps, CRS flags) are therefore
exactly what the backend produces; nothing is derived by hand.

Run it against a throwaway stack, never the one people use:
    FRONTEND_PORT=5183 BACKEND_PORT=8183 docker compose -p pcemap up --build -d
    python scripts/generate-footprint-fixture.py <ELVIS_KM dir> \
        frontend/src/features/map/__fixtures__/footprints-layers.json --api http://localhost:8183
    docker compose -p pcemap down -v

Fixtures in the repo: `footprints.json` (14 NSW 2013 tiles, Kurnell to Salmon Haul, EPSG:28356)
and `footprints-layers.json` (the 8 tiles of the ELVIS Kiama folder: two surveys, two CRS).
Only the generated JSON is committed, never the point clouds. Standard library only.
"""

import argparse
import http.client
import json
import re
import sys
import uuid
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import HTTPCookieProcessor, Request, build_opener

CHUNK = 1024 * 1024


class Client:
    def __init__(self, base: str, username: str, password: str) -> None:
        self.base = base.rstrip("/")
        self.jar = CookieJar()
        self.opener = build_opener(HTTPCookieProcessor(self.jar))
        self.json("POST", "/api/auth/login", {"username": username, "password": password})

    def json(self, method: str, path: str, payload: object | None = None) -> object:
        data = None if payload is None else json.dumps(payload).encode()
        request = Request(
            self.base + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        with self.opener.open(request) as response:
            body = response.read()
        return json.loads(body) if body else None

    def upload(self, project_id: str, path: Path) -> None:
        """Streams the file as multipart/form-data without loading it in memory."""
        boundary = uuid.uuid4().hex
        head = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode()
        tail = f"\r\n--{boundary}--\r\n".encode()
        length = len(head) + path.stat().st_size + len(tail)
        url = urlparse(self.base)
        connection = http.client.HTTPConnection(url.hostname, url.port or 80, timeout=600)
        cookie = "; ".join(f"{c.name}={c.value}" for c in self.jar)
        connection.putrequest("POST", f"/api/projects/{project_id}/tiles")
        connection.putheader("Content-Type", f"multipart/form-data; boundary={boundary}")
        connection.putheader("Content-Length", str(length))
        connection.putheader("Cookie", cookie)
        connection.endheaders()
        connection.send(head)
        with path.open("rb") as handle:
            while chunk := handle.read(CHUNK):
                connection.send(chunk)
        connection.send(tail)
        response = connection.getresponse()
        body = response.read().decode()
        connection.close()
        if response.status >= 300:
            raise SystemExit(f"Upload of {path.name} failed: {response.status} {body}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("tiles_dir", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--api", default="http://localhost:8183")
    parser.add_argument("--user", default="e")
    parser.add_argument("--password", default="e")
    args = parser.parse_args()

    files = sorted(
        (p for p in args.tiles_dir.rglob("*") if p.suffix.lower() in {".las", ".laz"}),
        key=lambda p: p.name,
    )
    if not files:
        raise SystemExit(f"No .las or .laz files under {args.tiles_dir}")

    client = Client(args.api, args.user, args.password)
    project = client.json("POST", "/api/projects", {"name": "fixture"})
    project_id = project["id"]  # type: ignore[index]
    try:
        client.json("POST", f"/api/projects/{project_id}/lock")
        for path in files:
            client.upload(project_id, path)
        collection = client.json("GET", f"/api/projects/{project_id}/footprints")
    finally:
        try:
            client.json("DELETE", f"/api/projects/{project_id}")
        except Exception as error:  # the fixture is already written or the run has failed anyway
            print(f"Could not remove the throwaway project {project_id}: {error}", file=sys.stderr)

    text = json.dumps(collection, indent=1)
    # Random tile ids become stable ones (upload order); layer ids follow their first tile.
    tile_ids = [
        f["properties"]["id"]
        for f in collection["features"]  # type: ignore[index]
        if f["properties"]["kind"] == "tile"
    ]
    for index, old in enumerate(tile_ids, start=1):
        text = text.replace(old, f"tile_{index:02d}")
        text = text.replace(f"layer_{old.removeprefix('tile_')}", f"layer_{index:02d}")
    text = re.sub(r"(\d+\.\d{6})\d+", r"\1", text)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(text + "\n", encoding="utf-8")
    print(f"Wrote {len(collection['features'])} features ({len(files)} files) to {args.output}")  # type: ignore[index]


if __name__ == "__main__":
    main()
