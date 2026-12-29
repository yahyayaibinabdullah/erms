"""Run a test command on a private PostgreSQL server with a local socket."""

import argparse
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
def private_server(log, *, work_mem_mb=None):
    """Use a private server for all connections in one test run."""
    if work_mem_mb is not None and (type(work_mem_mb) is not int or work_mem_mb < 1):
        raise ValueError("Specify a positive integer for the working memory in MB.")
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
        options = f"-p 5432 -k {directory} -c listen_addresses=''"
        if work_mem_mb is not None:
            options += f" -c work_mem={work_mem_mb}MB"
        subprocess.run(
            [*control, "-l", log, "-o", options, "start"],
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-mem-mb", type=int, help="Set work_mem in MB for this private server only.")
    parser.add_argument("server_log")
    parser.add_argument("test_script")
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    with private_server(args.server_log, work_mem_mb=args.work_mem_mb) as env:
        sys.exit(subprocess.run([sys.executable, args.test_script, *args.arguments], env=env).returncode)
