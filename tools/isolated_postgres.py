"""Run a test command on a private PostgreSQL server with a local socket."""

from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import psycopg
from psycopg.conninfo import make_conninfo


def _binary(name):
    path = shutil.which(name)
    if path:
        return path
    bindir = subprocess.check_output(["pg_config", "--bindir"], text=True).strip()
    return str(Path(bindir) / name)


@contextmanager
def private_server(log):
    """Give the existing disposable database runners their own lock memory."""
    log = Path(log).resolve()
    log.parent.mkdir(parents=True, exist_ok=True)
    # Keep the socket path short on macOS. Only the current account can open the directory.
    with TemporaryDirectory(prefix="erms-pg-", dir="/tmp") as directory:
        data = Path(directory) / "data"
        subprocess.run(
            [
                _binary("initdb"),
                "-D",
                data,
                "--username=postgres",
                "--encoding=UTF8",
                "--locale=en_US.UTF-8",
                "--auth-local=trust",
                "--auth-host=reject",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        control = [_binary("pg_ctl"), "-D", data, "-w"]
        subprocess.run(
            [*control, "-l", log, "-o", f"-p 5432 -k {directory} -c listen_addresses=''", "start"],
            check=True,
        )
        url = make_conninfo(host=directory, dbname="postgres", user="postgres", port=5432)
        try:
            yield dict(os.environ, DATABASE_URL=url, MESSAGING_LISTENER_DATABASE_URL="")
        finally:
            try:
                with psycopg.connect(url, autocommit=True) as admin:
                    remaining = admin.execute(
                        "SELECT datname FROM pg_database WHERE NOT datistemplate AND datname <> 'postgres'"
                    ).fetchall()
                    if remaining:
                        raise RuntimeError(f"Test databases still present at shutdown: {remaining}")
                    print("No test databases remain on the private server.", flush=True)
            finally:
                subprocess.run([*control, "-m", "fast", "stop"], check=True)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit("Usage: isolated_postgres.py SERVER_LOG TEST_SCRIPT [ARG ...]")
    with private_server(sys.argv[1]) as env:
        sys.exit(subprocess.run([sys.executable, *sys.argv[2:]], env=env).returncode)
