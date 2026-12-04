"""Run the search gate on disposable Linux PostgreSQL; leave no container/volume."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import threading
import time
from uuid import uuid4

import psycopg


@contextmanager
def sample_linux_io(url, output):
    """Observe only the disposable container, separately from client-host counters."""
    stop = threading.Event()
    samples = []

    def collect():
        with psycopg.connect(url, autocommit=True) as observer:
            while not stop.is_set():
                workers = observer.execute("""SELECT wait_event, count(*) FROM pg_stat_activity
                    WHERE backend_type = 'io worker' GROUP BY wait_event""").fetchall()
                sample = {'time': time.time(), 'worker_waits': workers}
                if len(samples) % 10 == 0:
                    sample['cgroup_io_stat'] = observer.execute(
                        "SELECT pg_read_file('/sys/fs/cgroup/io.stat', 0, 65536, true)"
                    ).fetchone()[0]
                samples.append(sample)
                stop.wait(0.1)

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(collect)
        try:
            yield
        finally:
            stop.set()
            future.result()
            output.write_text(json.dumps(samples) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', required=True, help='An existing local PostgreSQL 18 image/tag or digest; never pulled')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--settle-seconds', type=int, default=0)
    parser.add_argument('--workload', choices=('standard', 'large-text', 'cold-ranking', 'classification-tree', 'counter-pages'), default='standard')
    parser.add_argument('--resource-types', action='store_true', help='Include equivalent-access typed resources')
    parser.add_argument('--type-text', action='store_true', help='Verify type-specific Text matching and ranks')
    parser.add_argument('--code-generators', action='store_true', help='Include the standard generator ordering/navigation matrix')
    parser.add_argument('--code-generators-only', action='store_true', help='Measure only generator ordering/navigation on the standard large fixture')
    parser.add_argument('--sample-waits-and-io', action='store_true',
                        help='Collect PostgreSQL waits and client-host disk counters for the large-text workload')
    parser.add_argument('--ranking-io-concurrency', type=int, choices=range(1001), metavar='N',
                        help='Override effective_io_concurrency only during large-text ranking')
    parser.add_argument('--io-workers', type=int, choices=range(1, 33), metavar='N',
                        help='Set the I/O worker count on this disposable PostgreSQL instance')
    args = parser.parse_args()
    args.code_generators |= args.code_generators_only
    if args.workload == 'counter-pages' and (args.resource_types or args.type_text):
        parser.error('counter-pages uses its own counter scopes and permission fixtures')
    if args.workload=='classification-tree' and args.type_text:
        parser.error('classification-tree is a separate representative workload')
    args.resource_types |= args.workload=='classification-tree'
    if args.code_generators and args.workload != 'standard':
        parser.error('generator ordering requires the standard workload')
    if args.workload == 'cold-ranking' and (args.resource_types or args.type_text):
        parser.error('typed fixtures require the standard or large-text workload')
    if args.workload != 'large-text' and (args.sample_waits_and_io or args.ranking_io_concurrency is not None):
        parser.error('wait sampling and ranking I/O overrides require the large-text workload')
    if args.output.exists() or args.repeats < 1 or not 0 <= args.settle_seconds <= 300:
        parser.error('output must be new, repeats positive, and settle-seconds between 0 and 300')
    root = Path(__file__).resolve().parents[1]
    name = 'erms-search-perf-linux-' + uuid4().hex
    password = secrets.token_urlsafe(24)
    created, child = False, None
    evidence = {'container': name, 'image': args.image, 'container_removed': False}
    report = args.output.with_name(args.output.name + '-linux.json')
    report.parent.mkdir(parents=True, exist_ok=True)

    def docker(*arguments, check=True):
        return subprocess.run(['docker', *arguments], check=check, text=True, capture_output=True, timeout=60)

    def interrupted(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupted)
    try:
        image = json.loads(docker('image', 'inspect', args.image).stdout)[0]
        evidence['image_id'] = image['Id']
        # The image declares a VOLUME at /var/lib/postgresql. Mask that UNUSED
        # path to prevent Docker creating an anonymous volume. Actual PGDATA,
        # including WAL and query spill, lives on the Linux container's writable
        # disk layer at /tmp/search-gate-pgdata, NOT on tmpfs. Do not disable
        # checksums, WAL or fsync to improve this benchmark.
        # Pass the temporary password in the child environment, not arguments
        # or evidence logs. It has no relationship to any persistent database.
        environment = {**os.environ, 'POSTGRES_PASSWORD': password}
        # A failed `docker run` may still have created its uniquely named
        # container, so inspect/remove it in finally even if startup fails.
        created = True
        server_args = ['postgres', '-c', f'io_workers={args.io_workers}'] if args.io_workers is not None else []
        subprocess.run(['docker', 'run', '--detach', '--pull=never', '--name', name,
                        '--publish', '127.0.0.1::5432',
                        '--tmpfs', '/var/lib/postgresql:rw,size=1m',
                        '--env', 'PGDATA=/tmp/search-gate-pgdata',
                        '--env', 'POSTGRES_INITDB_ARGS=--data-checksums',
                        '--env', 'POSTGRES_PASSWORD', image['Id'], *server_args],
                       env=environment, check=True, capture_output=True, text=True, timeout=60)
        # Docker Desktop can return from run before the ephemeral host binding
        # appears in inspect. Wait for the binding as part of startup readiness.
        deadline = time.monotonic() + 60
        while True:
            container = json.loads(docker('inspect', name).stdout)[0]
            assert not any(m['Type'] == 'volume' for m in container['Mounts']), 'Unexpected Docker volume'
            bindings = container['NetworkSettings']['Ports'].get('5432/tcp') or []
            if bindings:
                port = bindings[0]['HostPort']
                break
            if not container['State']['Running'] or time.monotonic() >= deadline:
                raise RuntimeError('Disposable PostgreSQL port did not become ready: ' + docker('logs', name).stderr)
            time.sleep(0.25)
        url = f'postgresql://postgres:{password}@127.0.0.1:{port}/postgres'
        deadline = time.monotonic() + 60
        while True:
            try:
                with psycopg.connect(url, connect_timeout=2) as connection:
                    evidence['postgres'] = connection.execute('SELECT version()').fetchone()[0]
                    for setting in ('data_directory', 'data_checksums', 'fsync', 'full_page_writes'):
                        evidence[setting] = connection.execute('SHOW ' + setting).fetchone()[0]
                    assert all(evidence[k] == 'on' for k in ('data_checksums', 'fsync', 'full_page_writes'))
                    if args.io_workers is not None:
                        evidence['io_workers'] = connection.execute('SHOW io_workers').fetchone()[0]
                        assert int(evidence['io_workers']) == args.io_workers
                break
            except psycopg.OperationalError:
                if time.monotonic() >= deadline:
                    raise RuntimeError('Disposable Linux PostgreSQL did not become ready') from None
                time.sleep(0.25)
        print('Disposable Linux PostgreSQL ready: ' + name, flush=True)
        gate = {'standard': 'check_search_performance.py',
                'classification-tree':'check_search_performance.py',
                'counter-pages':'check_search_performance.py',
                'large-text': 'check_large_text_search_performance.py',
                'cold-ranking': 'check_cold_ranking_performance.py'}[args.workload]
        evidence['workload'] = args.workload
        evidence.update(resource_types=args.resource_types, type_text=args.type_text,
                        code_generators=args.code_generators,code_generators_only=args.code_generators_only)
        command = [sys.executable, str(root / 'tools' / gate), '--repeats', str(args.repeats),
                   '--output', str(args.output), '--settle-seconds', str(args.settle_seconds)]
        if args.workload=='classification-tree':
            command.append('--classification-tree-only')
        if args.workload == 'counter-pages':
            command.append('--counter-pages-only')
        if args.workload == 'cold-ranking':
            command.extend(['--container', name])
        if args.resource_types:
            command.append('--resource-types')
        if args.type_text:
            command.append('--type-text')
        if args.code_generators:
            command.append('--code-generators')
        if args.code_generators_only:
            command.append('--code-generators-only')
        if args.sample_waits_and_io:
            command.append('--sample-waits-and-io')
        if args.ranking_io_concurrency is not None:
            command.extend(['--ranking-io-concurrency', str(args.ranking_io_concurrency)])
        sampler = sample_linux_io(url, args.output.with_name(args.output.name + '-linux-io.json'))
        with sampler if args.sample_waits_and_io else nullcontext():
            child = subprocess.Popen(command, cwd=root, env={**os.environ, 'DATABASE_URL': url})
            evidence['test_exit_code'] = child.wait()
        return evidence['test_exit_code']
    finally:
        if child is not None and child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=30)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=10)
        try:
            if created:
                inspected = docker('inspect', name, check=False)
                if inspected.returncode == 0:
                    docker('rm', '--force', '--volumes', name)
                elif 'No such' not in inspected.stderr:
                    raise RuntimeError('Could not verify disposable-container cleanup: ' + inspected.stderr)
                evidence['container_removed'] = True
                print('Removed disposable Linux container: ' + name, flush=True)
        finally:
            report.write_text(json.dumps(evidence, indent=2) + '\n')


if __name__ == '__main__':
    sys.exit(main())
