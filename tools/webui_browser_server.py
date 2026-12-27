"""Disposable browser-test instrumentation; never imported by production startup.

Records API request metadata, and supports explicitly controlled read failures
and delays. No headers, cookies, request bodies or response bodies are logged.
"""
import argparse
from contextlib import ExitStack, nullcontext
import asyncio
import json
import os
from pathlib import Path
import time
from tools.webui_test_events import EventWriter

class ObservedAPI:
    def __init__(self, app, directory, lifespan_context=None):
        self.lifespan_context = lifespan_context or nullcontext()
        self.app, self.directory = app, Path(directory)
        self.started_events = EventWriter(self.directory / 'requests-started.jsonl')
        self.finished_events = EventWriter(self.directory / 'requests.jsonl')

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'lifespan':
            try:
                with self.lifespan_context:
                    return await self.app(scope, receive, send)
            finally:
                self.started_events.close()
                self.finished_events.close()
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        started = time.monotonic()
        status = None
        control = self.directory / 'control.json'
        instruction = json.loads(control.read_text()) if control.exists() else {}
        query = scope['query_string'].decode()
        matched = (instruction.get('path') == scope['path'] and instruction.get('method', 'GET') == scope['method']
                   and instruction.get('query', query) == query)
        entry = dict(method=scope['method'], path=scope['path'], query=query,
                     controlled=matched)
        self.started_events.append(entry)

        async def observed(message):
            nonlocal status
            if message['type'] == 'http.response.start':
                status = message['status']
            await send(message)

        try:
            if matched:
                if instruction.get('hold'):
                    deadline = time.monotonic() + 30
                    while control.exists() and json.loads(control.read_text()) == instruction:
                        if time.monotonic() >= deadline:
                            raise RuntimeError('Disposable test did not release its held response')
                        await asyncio.sleep(.05)
                await asyncio.sleep(instruction.get('delay', 0))
                if instruction.get('status'):
                    status = instruction['status']
                    body = json.dumps({'detail': 'Controlled disposable test failure'}).encode()
                    await observed({'type': 'http.response.start', 'status': status,
                                    'headers': [(b'content-type', b'application/json')]})
                    await observed({'type': 'http.response.body', 'body': body})
                    return
            await self.app(scope, receive, observed)
        finally:
            entry.update(status=status, milliseconds=round(1000*(time.monotonic()-started),2))
            self.finished_events.append(entry)


ERROR_CAPTURE = b'''<script>
window.__webuiTestErrors=[];
window.__webuiTestClicks=[];
document.addEventListener('click',e=>{const target=e.target.closest('button,input,[role=option]') || e.target;
window.__webuiTestClicks.push({id:target.id,tag:target.tagName});},true);
const recordWebuiError=(kind,message)=>window.__webuiTestErrors.push({kind,message:String(message)});
window.addEventListener('error',e=>window.__webuiTestErrors.push({kind:'error',
message:String(e.message || 'Resource/event error'),filename:e.filename || null,
target:e.target && e.target.tagName || null,
resource:e.target && (e.target.src || e.target.href) || null,
eventType:e.constructor.name}),true);
window.addEventListener('unhandledrejection',e=>recordWebuiError('unhandledrejection',e.reason));
for(const kind of ['warn','error']){const original=console[kind];console[kind]=(...args)=>{
recordWebuiError(kind,args.join(' '));return original.apply(console,args);};}
</script>'''


class BrowserDiagnostics:
    """Install error observation before page scripts, without changing UI/CSS."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        start = None
        body = bytearray()

        async def observed(message):
            nonlocal start
            if message['type'] == 'http.response.start':
                headers = dict(message.get('headers', []))
                if b'text/html' in headers.get(b'content-type', b'') and b'content-encoding' not in headers:
                    start = message
                    return
            if start is not None and message['type'] == 'http.response.body':
                body.extend(message.get('body', b''))
                if not message.get('more_body', False):
                    modified = bytes(body).replace(b'<head>', b'<head>'+ERROR_CAPTURE, 1)
                    start['headers'] = [(k,v) for k,v in start['headers'] if k != b'content-length']
                    start['headers'].append((b'content-length', str(len(modified)).encode()))
                    await send(start)
                    await send({'type':'http.response.body', 'body':modified})
                return
            await send(message)
        await self.app(scope, receive, observed)


def install_client_diagnostics(directory):
    """Read-only lifecycle metadata for disposable UI requests; never log payloads/tokens."""
    import functools
    import traceback
    from frontend.webui.api_client import ErmsApiClient

    events = EventWriter(Path(directory) / 'ui-client-events.jsonl')
    request = ErmsApiClient.request
    cancel = ErmsApiClient.cancel_pending_reads
    close = ErmsApiClient.close

    def record(client, event, **fields):
        row = dict(client=id(client), event=event, monotonic=time.monotonic(), **fields)
        events.append(row)

    @functools.wraps(request)
    async def observed_request(client, method, path, **kwargs):
        record(client, 'request-start', method=method, path=path)
        try:
            result = await request(client, method, path, **kwargs)
        except BaseException as error:
            cause = error.__cause__
            record(client, 'request-error', method=method, path=path, error_type=type(error).__name__,
                   status_code=getattr(error, 'status_code', None),
                   cause_type=type(cause).__name__ if cause is not None else None,
                   cause_message=str(cause) if cause is not None else None)
            raise
        record(client, 'request-finish', method=method, path=path)
        return result

    @functools.wraps(cancel)
    def observed_cancel(client):
        record(client, 'cancel-reads', pending=sum(not t.done() for t in client._inflight_reads.values()),
               callers=[f.name for f in traceback.extract_stack(limit=9)[:-1]])
        return cancel(client)

    @functools.wraps(close)
    async def observed_close(client):
        record(client, 'close')
        return await close(client)

    ErmsApiClient.request = observed_request
    ErmsApiClient.cancel_pending_reads = observed_cancel
    ErmsApiClient.close = observed_close


def main():
    from psycopg.conninfo import conninfo_to_dict
    parser = argparse.ArgumentParser()
    parser.add_argument('--fd', type=int, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--office-service', action='store_true')
    parser.add_argument('--office-workers', type=int, choices=(0, 1, 2, 3))
    parser.add_argument('--observe-pdf', action='store_true')
    parser.add_argument('--picklist-pool', action='store_true')
    parser.add_argument('--measure-picklists', action='store_true')
    args = parser.parse_args()
    if not conninfo_to_dict(os.environ['DATABASE_URL'])['dbname'].startswith('erms_webui_test_'):
        raise RuntimeError('Browser instrumentation requires the disposable test runner')
    import uvicorn
    from backend.services.api.main import app
    if args.observe_pdf:
        from tools.pdf_benchmark_transport import observe_storage
        observe_storage(args.output)
    if args.picklist_pool:
        from backend.services.api.document_conversion import _libreoffice_binary
        from backend.services.api.office_pool import launcher_pool
        from backend.services.api import picklist_pool
        from backend.services.api.config import integer_environment
        with ExitStack() as stack:
            workers = int(os.environ.get("LIBREOFFICE_WORKERS", "2"))
            if workers < 1:
                raise ValueError("At least one LibreOffice worker is necessary.")
            stack.enter_context(launcher_pool(workers, _libreoffice_binary()))
            processors = integer_environment("PICKLIST_WORKERS", 2, minimum=1)
            stack.enter_context(picklist_pool.launcher_pool(processors))
            if args.measure_picklists:
                from tools.picklist_performance import observe
                stack.enter_context(observe(args.output, workers, processors))
            uvicorn.run(ObservedAPI(app, args.output), fd=args.fd)
    elif args.office_workers is not None:
        from tools.office_preview_benchmark.pool import converter, service_pool
        if args.office_service:
            converter = service_pool
        observed = ObservedAPI(app, args.output, converter(args.output, args.office_workers))
        uvicorn.run(observed, fd=args.fd, lifespan="on")
    else:
        uvicorn.run(ObservedAPI(app,args.output), fd=args.fd)


if __name__ == '__main__':
    main()
