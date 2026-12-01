"""Run HTTP integration tests in a disposable local PostgreSQL cluster."""

import os
from pathlib import Path
import platform
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory


def main():
    if not os.environ.get("PG_BIN"):
        raise SystemExit("Set PG_BIN to the PostgreSQL 16 bin directory.")
    pg_bin = Path(os.environ["PG_BIN"]).resolve()
    root = Path(__file__).resolve().parent
    with TemporaryDirectory(prefix="academy-proof-", dir="/tmp") as temp:
        sandbox = Path(temp)
        data = sandbox / "data"

        def pg(tool, *args):
            result = subprocess.run(
                [str(pg_bin / tool), *map(str, args)], text=True, capture_output=True, timeout=30
            )
            if result.returncode:
                print(result.stdout + result.stderr, file=sys.stderr)
                result.check_returncode()
            return result.stdout.strip()

        version = pg("postgres", "--version")
        if not version.startswith("postgres (PostgreSQL) 16."):
            raise SystemExit(f"PostgreSQL 16 is required for the proof, got {version}.")
        command = ["-m", "pytest", "-q", "-p", "no:cacheprovider", *sys.argv[1:]]
        print(f"Python {platform.python_version()} | {platform.system()} {platform.machine()} | {version}", flush=True)
        print("Test command:", shlex.join(["python", *command]), flush=True)
        pg("initdb", "-D", data, "-U", "academy_test", "-A", "trust",
           "-E", "UTF8", "--no-locale", "--no-sync")
        try:
            pg(
                "pg_ctl", "-D", data, "-l", sandbox / "postgres.log", "-w", "-s",
                "-o", f"-c listen_addresses='' -c unix_socket_directories={sandbox} "
                      "-c unix_socket_permissions=0700 -c timezone=UTC",
                "start",
            )
            return subprocess.run(
                [sys.executable, *command], cwd=root,
                env={**os.environ, "ACADEMY_PROOF_SOCKET": temp, "PYTHONDONTWRITEBYTECODE": "1"}, check=False,
            ).returncode
        finally:
            if (data / "postmaster.pid").is_file():
                pg("pg_ctl", "-D", data, "-m", "fast", "-w", "-s", "stop")


if __name__ == "__main__":
    raise SystemExit(main())
