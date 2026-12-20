from __future__ import annotations

import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from app.db.connection import connect

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")


def _discover(directory: Path) -> list[tuple[int, str, Path]]:
    found: dict[int, tuple[int, str, Path]] = {}
    for file in sorted(directory.glob("*.sql")):
        match = _NAME.match(file.name)
        if match is None:
            raise ValueError(f"Migration file name must be NNNN_name.sql: {file.name}")
        version = int(match.group(1))
        if version in found:
            raise ValueError(
                f"Two migrations share the number {version:04d}: "
                f"{found[version][2].name} and {file.name}"
            )
        found[version] = (version, match.group(2), file)
    return [found[version] for version in sorted(found)]


def run_migrations(connection: sqlite3.Connection, directory: Path = MIGRATIONS_DIR) -> list[int]:
    """Apply the migrations that are not recorded yet, in numeric order, each in
    its own transaction. Returns the versions applied by this call."""
    connection.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
    )
    applied = {
        row["version"] for row in connection.execute("SELECT version FROM schema_migrations")
    }
    newly_applied: list[int] = []
    for version, name, file in _discover(directory):
        if version in applied:
            continue
        stamp = datetime.now(UTC).isoformat(timespec="milliseconds")
        script = (
            "BEGIN IMMEDIATE;\n"
            f"{file.read_text(encoding='utf-8')}\n;"
            "INSERT INTO schema_migrations (version, name, applied_at) "
            f"VALUES ({version}, '{name}', '{stamp}');\n"
            "COMMIT;"
        )
        try:
            connection.executescript(script)
        except BaseException:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise
        newly_applied.append(version)
    return newly_applied


def migrate(path: Path, directory: Path = MIGRATIONS_DIR) -> list[int]:
    connection = connect(path)
    try:
        return run_migrations(connection, directory)
    finally:
        connection.close()
