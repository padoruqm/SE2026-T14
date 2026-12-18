from __future__ import annotations

import json
import os
import shlex
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path


def _has_test_shell() -> bool:
    if not shutil.which("bash"):
        return False
    if os.name != "nt":
        return True
    try:
        result = subprocess.run(
            ["bash", "-lc", "uname -s"], capture_output=True, text=True, check=False
        )
    except OSError:
        return False
    return result.returncode == 0 and result.stdout.strip() == "Linux"


@unittest.skipUnless(_has_test_shell(), "requires bash (or WSL on Windows)")
class OperationsScriptsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.temp = Path(self.temporary_directory.name)
        self.root = Path(__file__).resolve().parents[2]
        self.bin = self.temp / "bin"
        self.bin.mkdir()
        self.log = self.temp / "docker.jsonl"
        self._write_fake_docker()

    def _write_fake_docker(self) -> None:
        fake_docker = self.bin / "docker"
        fake_docker.write_text(
            """#!/usr/bin/env python3
import json
import os
import subprocess
import sqlite3
import sys
import tarfile
import tempfile
from pathlib import Path

args = sys.argv[1:]
with open(os.environ["DOCKER_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(args) + "\\n")

def mount_path(suffix):
    for arg in args:
        if arg.endswith(suffix):
            return arg[: -len(suffix)]
    raise RuntimeError(f"mount {suffix} not found: {args}")

if args[:2] == ["compose", "run"]:
    command = " ".join(args)
    if "PRAGMA quick_check" in command:
        database = Path(mount_path(":/backup:ro")) / "app.db"
        db = None
        try:
            db = sqlite3.connect(database)
            return_code = 0 if db.execute("PRAGMA quick_check").fetchone()[0] == "ok" else 1
        except sqlite3.DatabaseError:
            return_code = 1
        finally:
            if db is not None:
                db.close()
    elif ":/backup" in command and ":/backup:ro" not in command:
        Path(mount_path(":/backup")).joinpath("app.db").write_bytes(b"sqlite snapshot")
        return_code = 0
    else:
        return_code = 0
elif args[:1] == ["run"]:
    command = " ".join(args)
    if "tar -tzf /backup/object-data.tar.gz" in command:
        archive = Path(mount_path(":/backup:ro")) / "object-data.tar.gz"
        return_code = subprocess.run(
            ["tar", "-tzf", str(archive)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        ).returncode
    elif "find /data -mindepth 1 -delete" in command:
        return_code = 17 if os.environ.get("DOCKER_FAKE_MODE") == "restore-fail" else 0
    elif "tar -C /data -czf /backup/object-data.tar.gz ." in command:
        if os.environ.get("DOCKER_FAKE_MODE") == "backup-fail":
            return_code = 17
        else:
            target = Path(mount_path(":/backup"))
            with tempfile.TemporaryDirectory() as empty:
                with tarfile.open(target / "object-data.tar.gz", "w:gz") as archive:
                    archive.add(empty, arcname=".")
            return_code = 0
    else:
        return_code = 0
else:
    return_code = 0
sys.exit(return_code)
""",
            encoding="utf-8",
            newline="\n",
        )
        fake_docker.chmod(0o755)

    def _run_script(
        self, script: str, *args: str, mode: str = ""
    ) -> subprocess.CompletedProcess[str]:
        script_path = self.root / "scripts" / script
        if os.name == "nt":

            def wsl_path(path: Path) -> str:
                drive, tail = os.path.splitdrive(str(path))
                return f"/mnt/{drive[0].lower()}{tail.replace(chr(92), '/')}"

            exports = "; ".join(
                (
                    f'export PATH={shlex.quote(wsl_path(self.bin))}:"$PATH"',
                    f"export DOCKER_LOG={shlex.quote(wsl_path(self.log))}",
                    f"export DOCKER_FAKE_MODE={shlex.quote(mode)}",
                    "export RESTORE_YES=1",
                )
            )
            command = " ".join(
                shlex.quote(item)
                for item in (
                    wsl_path(script_path),
                    *(wsl_path(Path(item)) if Path(item).drive else item for item in args),
                )
            )
            return subprocess.run(
                ["bash", "-lc", f"{exports}; bash {command}"],
                cwd=self.root,
                capture_output=True,
                text=True,
                check=False,
            )

        env = os.environ.copy()
        env["PATH"] = f"{self.bin}{os.pathsep}{env['PATH']}"
        env["DOCKER_LOG"] = str(self.log)
        env["DOCKER_FAKE_MODE"] = mode
        env["RESTORE_YES"] = "1"
        return subprocess.run(
            ["bash", str(script_path), *args],
            cwd=self.root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def _calls(self) -> list[list[str]]:
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def test_backup_stops_services_until_both_stores_are_captured_and_restarts(self) -> None:
        result = self._run_script("backup.sh", str(self.temp / "backups"))

        self.assertEqual(0, result.returncode, result.stderr)
        calls = self._calls()
        stop = next(i for i, call in enumerate(calls) if call[:2] == ["compose", "stop"])
        db_snapshot = next(i for i, call in enumerate(calls) if call[:2] == ["compose", "run"])
        object_snapshot = next(
            i
            for i, call in enumerate(calls)
            if call[:1] == ["run"] and "tar -C /data" in " ".join(call)
        )
        restart = next(i for i, call in enumerate(calls) if call[:3] == ["compose", "up", "-d"])
        self.assertLess(stop, db_snapshot)
        self.assertLess(db_snapshot, object_snapshot)
        self.assertLess(object_snapshot, restart)

    def test_backup_failure_attempts_to_restart_the_stack(self) -> None:
        result = self._run_script("backup.sh", str(self.temp / "backups"), mode="backup-fail")

        self.assertNotEqual(0, result.returncode)
        calls = self._calls()
        stop = next(i for i, call in enumerate(calls) if call[:2] == ["compose", "stop"])
        restart = next(i for i, call in enumerate(calls) if call[:3] == ["compose", "up", "-d"])
        self.assertLess(stop, restart)

    def test_corrupt_restore_archive_is_rejected_before_stopping_services(self) -> None:
        backup = self.temp / "corrupt"
        backup.mkdir()
        (backup / "app.db").write_bytes(b"unused by fake compose")
        (backup / "object-data.tar.gz").write_bytes(b"not a gzip archive")

        result = self._run_script("restore.sh", str(backup), mode="preflight")

        self.assertNotEqual(0, result.returncode)
        self.assertFalse(any(call[:2] == ["compose", "stop"] for call in self._calls()))

    def test_invalid_sqlite_backup_is_rejected_before_stopping_services(self) -> None:
        backup = self.temp / "invalid-db"
        backup.mkdir()
        (backup / "app.db").write_bytes(b"not a sqlite database")
        with tarfile.open(backup / "object-data.tar.gz", "w:gz"):
            pass

        result = self._run_script("restore.sh", str(backup))

        self.assertNotEqual(0, result.returncode)
        sqlite_check = next(
            call for call in self._calls() if "PRAGMA quick_check" in " ".join(call)
        )
        self.assertIn("mode=ro&immutable=1", " ".join(sqlite_check))
        self.assertFalse(any(call[:2] == ["compose", "stop"] for call in self._calls()))

    def test_restore_failure_attempts_to_restart_the_stack(self) -> None:
        backup = self.temp / "valid"
        backup.mkdir()
        db = sqlite3.connect(backup / "app.db")
        db.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY)")
        db.close()
        with tarfile.open(backup / "object-data.tar.gz", "w:gz"):
            pass

        result = self._run_script("restore.sh", str(backup), mode="restore-fail")

        self.assertNotEqual(0, result.returncode)
        calls = self._calls()
        stop = next(i for i, call in enumerate(calls) if call[:2] == ["compose", "stop"])
        restart = next(i for i, call in enumerate(calls) if call[:3] == ["compose", "up", "-d"])
        self.assertLess(stop, restart)
        self.assertIn("restarting the stack", result.stderr)


if __name__ == "__main__":
    unittest.main()
