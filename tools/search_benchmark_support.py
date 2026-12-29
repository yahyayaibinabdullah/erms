"""Observe host load and buffer diagnostic files outside timed search work."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from unittest.mock import patch
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import psutil
import psycopg
from psycopg.rows import dict_row


def local_db_cpu(connection):
    """Read CPU time only for a local database process."""
    if not connection.info.host.startswith("/") and connection.info.host not in ("localhost", "127.0.0.1", "::1"):
        return None
    try:
        usage = psutil.Process(connection.info.backend_pid).cpu_times()
        return usage.user + usage.system
    except psutil.Error:
        return None


@contextmanager
def route_setup_time(sample):
    """Measure the route setup inside the request on FastAPI versions that defer it."""
    from fastapi import routing
    router = getattr(routing, "_IncludedRouter", None)
    build = getattr(router, "_build_effective_context", None)
    if build is None:
        yield
        return
    sample["route_setup_ms"] = 0

    def timed_build(*args, **kwargs):
        start = time.perf_counter()
        result = build(*args, **kwargs)
        sample["route_setup_ms"] += (time.perf_counter() - start) * 1000
        return result

    with patch.object(router, "_build_effective_context", timed_build):
        yield


@contextmanager
def sample_waits_and_io(output, url, *, predicate_locks=False):
    """Sample the owned database and host disk totals without logging SQL text."""
    stop = threading.Event()
    samples = []

    def collect():
        with psycopg.connect(url, autocommit=True, row_factory=dict_row) as observer:
            while not stop.is_set():
                active = observer.execute("""
                    SELECT pid, wait_event_type, wait_event,
                           ltrim(query, E' \t\n\r') LIKE 'WITH ranked AS MATERIALIZED%' AS ranking
                    FROM pg_stat_activity
                    WHERE datname = current_database() AND pid <> pg_backend_pid()
                      AND backend_type = 'client backend' AND state = 'active'
                    ORDER BY pid
                """).fetchall()
                disk = psutil.disk_io_counters()
                samples.append({"time": time.time(), "active": active,
                                "available_bytes": psutil.virtual_memory().available,
                                "load": os.getloadavg()[0],
                                "host_read_bytes": disk.read_bytes, "host_write_bytes": disk.write_bytes})
                if predicate_locks:
                    samples[-1]["predicate_locks"] = observer.execute("""
                        SELECT count(*) AS entries, count(DISTINCT virtualtransaction) AS transactions
                        FROM pg_locks WHERE mode='SIReadLock'
                        AND database=(SELECT oid FROM pg_database WHERE datname=current_database())
                    """).fetchone()
                stop.wait(0.1)

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(collect)
        try:
            yield
        finally:
            stop.set()
            future.result()
            (output / "waits-and-host-io.jsonl").write_text(
                "".join(json.dumps(sample) + "\n" for sample in samples))


class HostMonitor:
    """Observe contention without stopping or reconfiguring host security."""
    def __init__(self, output):
        self.output, self.stop = output, threading.Event()
        self.samples = []
        self.thread = threading.Thread(target=self.run, daemon=True)

    def run(self):
        while not self.stop.is_set():
            result = subprocess.run(['ps', '-axo', 'pid=,pcpu=,rss=,time=,comm='],
                                    capture_output=True, text=True)
            lines = [line.strip() for line in result.stdout.splitlines() if len(line.split()) >= 5]
            busiest = sorted(lines, key=lambda line: float(line.split()[1]), reverse=True)[:20]
            # A whitelist alone misses competing services such as mediaanalysisd.
            # Record executable names, not command arguments or environment data.
            rows = list(dict.fromkeys(busiest + [line for line in lines if any(
                name in line.lower() for name in ('defender', 'wdav', 'docker', 'virtualmachine', 'postgres', 'python'))]))
            memory = None
            if sys.platform == 'darwin':
                memory = subprocess.run(['vm_stat'], capture_output=True, text=True).stdout
            elif Path('/proc/meminfo').exists():
                memory = Path('/proc/meminfo').read_text()
            self.samples.append({'time': time.time(), 'load': os.getloadavg(),
                                 'processes': rows, 'memory': memory, 'error': result.stderr})
            self.stop.wait(1)

    def close(self):
        self.stop.set()
        self.thread.join(5)
        # Buffer observations during the run. Creating/updating files each
        # second can itself trigger host security scans and distort timings.
        (self.output / 'host-processes.jsonl').write_text(
            ''.join(json.dumps(row) + '\n' for row in self.samples))



class BufferedOutput:
    """The original gate writes only via (output / name).write_text(...).

    Retain those artifacts until its complete timed phase has ended. The
    original oracle/EXPLAIN sequence remains unchanged and is documented; this
    prevents diagnostic file creation from triggering scans between requests.
    Flush in finally so correctness and latency failures retain their evidence.
    """
    def __init__(self, directory):
        self.directory, self.pending = directory, {}

    def __str__(self):
        return str(self.directory)

    def __truediv__(self, name):
        parent = self
        class Artifact:
            def write_text(self, content):
                parent.pending[name] = content
                return len(content)
        return Artifact()

    def flush(self):
        for name, content in self.pending.items():
            (self.directory / name).write_text(content)
        self.pending.clear()

# TestClient copies the caller context to each request worker. Do not use a
# global list for the current request when two users run the same operation.
_current_trace = ContextVar("benchmark_trace", default=None)


@contextmanager
def trace_request(details):
    token = _current_trace.set(details)
    try:
        details.update(time=time.time(), load=os.getloadavg()[0], stages=[])
        yield
    finally:
        _current_trace.reset(token)


@contextmanager
def trace_cache_sql():
    """Measure generated cache statements. Do not record parameters or search text."""
    original = psycopg.Connection.execute

    def measure(connection, statement, *args, **options):
        trace = _current_trace.get()
        if not trace or not isinstance(statement, psycopg.sql.Composable) or options.get("prepare") is not False:
            return original(connection, statement, *args, **options)
        cpu = local_db_cpu(connection)
        started = time.perf_counter()
        result = original(connection, statement, *args, **options)
        elapsed = time.perf_counter() - started
        end = local_db_cpu(connection)
        trace.setdefault("cache_sql", []).append(dict(
            elapsed_ms=elapsed * 1000, rows=result.rowcount, pid=connection.info.backend_pid,
            database_cpu_ms=None if cpu is None or end is None else (end - cpu) * 1000,
        ))
        return result

    with patch.object(psycopg.Connection, "execute", measure):
        yield


@contextmanager
def trace_operations(module, names):
    """Record elapsed time and local backend CPU. The intervals can overlap."""
    from contextlib import ExitStack

    def wrap(function):
        @wraps(function)
        def observed(connection, *args, **kwargs):
            trace = _current_trace.get()
            if trace is None:
                return function(connection, *args, **kwargs)
            row = dict(stage=function.__name__, pid=connection.info.backend_pid, time=time.time())
            trace["stages"].append(row)
            cpu = local_db_cpu(connection)
            start = time.perf_counter()
            try:
                return function(connection, *args, **kwargs)
            finally:
                row["elapsed_ms"] = (time.perf_counter() - start) * 1000
                end = local_db_cpu(connection)
                row["database_cpu_ms"] = None if cpu is None or end is None else (end - cpu) * 1000
        return observed

    with ExitStack() as stack:
        for name in names:
            stack.enter_context(patch.object(module, name, wrap(getattr(module, name))))
        yield


def plan_work(plan):
    """Report cumulative work at each boundary. Parent times include child times."""
    root = plan[0]

    def nodes(n):
        yield n
        for child in n.get("Plans", []):
            yield from nodes(child)

    def describe(n):
        return dict(name=n.get("Subplan Name", n["Node Type"]), rows=n["Actual Rows"],
                    loops=n["Actual Loops"], width=n["Plan Width"],
                    elapsed_ms=n["Actual Total Time"] * n["Actual Loops"],
                    temp_read=n.get("Temp Read Blocks", 0), temp_written=n.get("Temp Written Blocks", 0))

    return dict(statement=describe(root["Plan"]), execution_ms=root["Execution Time"],
                jit_ms=root.get("JIT", {}).get("Timing", {}).get("Total", 0),
                stages=[describe(n) for n in nodes(root["Plan"]) if n.get("Subplan Name", "").startswith("CTE ")])
