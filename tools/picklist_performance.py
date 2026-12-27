"""Measure real picklist previews in the disposable WebUI browser runner."""

from collections import defaultdict
from contextlib import contextmanager, ExitStack
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from math import ceil
import os
from pathlib import Path
import shutil
from statistics import median
from threading import Barrier, Lock, local
import time
from unittest.mock import patch
from uuid import uuid4

SIZES = (1, 2, 10, 50, 100)
BASE = "/api/v1/physical-requests"
SPACES = "/api/v1/physical-spaces"
USERS = (
    ("admin", "Test administrator"),
    ("viewer", "Test viewer"),
    ("pick3", "Picker three"),
    ("pick4", "Picker four"),
)
ROUNDS = 2
TARGET_MS = {1: 1000, 2: 1000, 10: 1500, 50: 2000, 100: 3000}


def seed(directory):
    """Give four test workers access to the same physical units."""
    import psycopg
    from tools.seed_webui_regression import disposable_url
    from tools.webui_browser_spaces import seed_spaces

    seed_spaces()
    with psycopg.connect(disposable_url()) as db:
        db.execute("SELECT set_config('app.event_source','seeding',true)")
        role = db.execute("SELECT id FROM roles WHERE code='ARCHIVE'").fetchone()[0]
        for email, name in USERS[2:]:
            uid = db.execute(
                "INSERT INTO users(name,email) VALUES(%s,%s) RETURNING id",
                (name, email + "@test.invalid"),
            ).fetchone()[0]
            db.execute(
                """INSERT INTO user_credentials(user_id,password_hash,must_change_password)
                SELECT %s,c.password_hash,false FROM user_credentials c
                JOIN users u ON u.id=c.user_id WHERE u.email='viewer@test.invalid'""",
                (uid,),
            )
        db.execute(
            """INSERT INTO user_role_assignments(user_id,role_id)
            SELECT id,%s FROM users WHERE email IN ('viewer@test.invalid','pick3@test.invalid','pick4@test.invalid')""",
            (role,),
        )
        db.execute(
            "SELECT set_config('app.user_id',(SELECT id::text FROM users WHERE email='admin@test.invalid'),true)"
        )
        ids = db.execute(
            """INSERT INTO aggregations
            (aggregation_number,title,classification_id,owning_org_unit_id,medium)
            SELECT 'PICK-'||lpad(n::text,3,'0'),
              CASE WHEN mod(n,2)=1 THEN 'Purchase order ' ELSE 'طلب شراء ' END||n,
              (SELECT min(id) FROM classifications WHERE is_terminal),r.org_unit_id,'physical'
            FROM roles r CROSS JOIN generate_series(1,100) n WHERE r.id=%s
            ORDER BY n RETURNING id""",
            (role,),
        ).fetchall()
        items = [row[0] for row in ids]
        db.execute(
            """INSERT INTO aggregation_acl_grants(aggregation_id,principal_type,role_id,permission_id)
            SELECT a,'role',%s,id FROM unnest(%s::bigint[]) a CROSS JOIN permissions
            WHERE code IN ('aggregation.view','aggregation.location.change',
            'aggregation.physical_request.create','aggregation.physical_request.fulfil')
            ON CONFLICT DO NOTHING""",
            (role, items),
        )
        record_id = db.execute(
            """WITH parent AS (
              INSERT INTO aggregations
                (aggregation_number,title,classification_id,owning_org_unit_id,medium)
              SELECT 'PDF-BENCH','Test previews',classification_id,owning_org_unit_id,'digital'
              FROM aggregations WHERE aggregation_number='TEST-AGG' RETURNING id
            )
            INSERT INTO records(aggregation_id,record_number,title,medium)
            SELECT id,'PDF-BENCH','Test notes','digital' FROM parent RETURNING id"""
        ).fetchone()[0]
    (Path(directory) / "document-record.json").write_text(json.dumps(record_id))
    (Path(directory) / "units.json").write_text(json.dumps(items))


@contextmanager
def observe(output, workers, processors):
    """Record each print step in the API thread that runs the print command."""
    from docx import Document
    from backend.services.api import (
        office_pool,
        physical_picklist as pick,
        physical_request_groups as groups,
    )
    from tools.seed_webui_regression import disposable_url
    from tools.webui_test_events import EventWriter

    disposable_url()
    assert office_pool.endpoint()
    template = output / "picklist.default.docx"
    shutil.copyfile(pick.DIRECTORY / template.name, template)
    custom = Document(template)
    custom.add_paragraph("Local edition")
    custom.save(output / "custom.docx")
    events = EventWriter(output / "stages.jsonl")
    state = local()
    event_lock = Lock()
    original = groups.pick_rows

    def read(*args, **kwargs):
        start = time.perf_counter()
        data = original(*args, **kwargs)
        duration = elapsed(start)
        if kwargs.get("printing"):
            if getattr(state, "job", None) is None:
                state.job = dict(
                    first_read=duration,
                    items=len(data["items"]),
                    workers=workers,
                    processors=processors,
                    custom=(output / "picklist.custom.docx").exists(),
                )
            else:
                with event_lock:
                    events.append(dict(state.job, second_read=duration))
                state.job = None
        return data

    def timed(fn, key):
        def call(*args, **kwargs):
            start = time.perf_counter()
            value = fn(*args, **kwargs)
            if getattr(state, "job", None) is None:
                return value
            if key == "processing":
                phase = "fill" if args[0] == "prepare" else "barcode_pdf"
                state.job[phase] = elapsed(start)
                state.job.update(value[2])
                return value
            state.job[key] = elapsed(start)
            if key == "conversion":
                state.job.update(value)
            if key == "verify":
                state.job["pages"] = value
                state.job["digest"] = sha256(args[0]).hexdigest()
                name = uuid4().hex + ".pdf"
                (output / name).write_bytes(args[0])
                state.job["file"] = name
            return value

        return call

    with ExitStack() as stack:
        stack.callback(events.close)
        stack.enter_context(patch.object(pick, "DIRECTORY", output))
        stack.enter_context(patch.object(groups, "pick_rows", read))
        for module, name, key in (
            (pick.picklist_pool, "run", "processing"),
            (office_pool, "request_export", "conversion"),
            (pick.word, "verify_pdf", "verify"),
        ):
            stack.enter_context(
                patch.object(module, name, timed(getattr(module, name), key))
            )
        yield


def elapsed(start):
    return round((time.perf_counter() - start) * 1000, 2)


def setup(page):
    """Use the API to place the items and approve a single request."""
    api = page.api

    def first(kind, q=""):
        response = api.get(f"{SPACES}/setup-options/{kind}", params={"q": q})
        response.raise_for_status()
        return response.json()["items"][0]["id"]

    def post(path, **kwargs):
        response = api.post(path, timeout=120, **kwargs)
        response.raise_for_status()
        return response

    level = first("security")
    contact = first("contacts", "admin@test.invalid")
    site = post(
        SPACES + "/sites",
        json=dict(
            levels=["site", "shelf"],
            creating_role_id=first("creating-roles", "ARCHIVE"),
            code="PK",
            name="Archive",
            security_level_id=level,
            storage_order=1,
            address="Archive Road",
            telephone="+971 123",
            contact_user_id=contact,
            box_usage="optional",
            terminal_limit=100,
        ),
    ).json()["id"]

    def version(path):
        return {"If-Match": str(api.get(path).json()["version"])}

    node = f"{SPACES}/nodes/{site}"
    shelf = post(
        node + "/children",
        headers=version(node),
        json=dict(
            code="SH01",
            name="Shelf",
            security_level_id=level,
            storage_order=1,
        ),
    ).json()["id"]
    post(f"{SPACES}/sites/{site}/publish", headers=version(node))
    units = json.loads((page.args.output / "units.json").read_text())
    for unit in units:
        path = f"/api/v1/aggregations/{unit}"
        post(
            path + "/location",
            headers=version(path),
            json=dict(
                current_space_id=shelf,
                assigned_space_id=shelf,
                reason="Register storage",
            ),
        )
    request = post(
        BASE,
        json=dict(
            command_id=str(uuid4()),
            aggregation_ids=units,
            recipient_id=contact,
            purpose="Picklist benchmark",
            starts_at="2020-01-01T09:00Z",
            ends_at="2030-01-01T12:00Z",
            return_at="2030-01-04T09:00Z",
        ),
    ).json()
    group = f"{BASE}/groups/{request['id']}"
    lines = [dict(id=i, version=1) for i in request["line_ids"]]
    post(
        group + "/decisions",
        json=dict(
            command_id=str(uuid4()),
            action="approve",
            begin_review=True,
            lines=lines,
        ),
    )
    return group


def open_size(page, count):
    """Select the same items across the five-row pages that a worker sees."""
    from tools.check_webui_browser import plain
    from tools.webui_browser_spaces import request_click

    def wait_for(n):
        return page.wait.until(
            lambda _: next(
                (
                    b
                    for b in page.visible("[data-group-action=pick]")
                    if f"({n})" in plain(b.text)
                ),
                False,
            )
        )

    wait_for(5)
    if count < 5:
        request_click(page, lambda: page.one("[data-mark-page]"))
        page.wait.until(lambda _: not page.visible("[data-group-action=pick]"))
        for i in range(count):
            request_click(
                page, lambda: page.visible("[data-group-line] .q-checkbox")[i]
            )
            wait_for(i + 1)
    else:

        def page_button(number):
            pager = page.one(".q-pagination", scope=page.one("[data-request-group]"))
            buttons = page.visible("button", pager)
            return next(b for b in buttons if plain(b.text) == str(number))

        for n in range(2, count // 5 + 1):
            previous = page.visible("[data-group-line]")[0].id
            request_click(page, lambda: page_button(n))
            page.wait.until(
                lambda _: (rows := page.visible("[data-group-line]"))
                and rows[0].id != previous
            )
            request_click(page, lambda: page.one("[data-mark-page]"))
            wait_for(5 * n)
    request_click(page, lambda: wait_for(count))
    page.one("[data-print-picklist]")
    request_click(page, lambda: page.one("[data-mark-all]"))
    page.wait.until(
        lambda _: f"{count} / {count}" in page.one("[data-picked-count]").text
    )


def close_preview(page):
    from tools.webui_browser_spaces import request_click

    request_click(page, lambda: page.one("[data-preview-back]"))
    page.wait.until(lambda _: not page.visible("[data-pick-preview]"))
    page.wait.until(lambda _: page.one("[data-print-picklist]").is_enabled())


def check_back(page, path):
    """Hold one response. Check Back and both output controls before the PDF arrives."""
    from tools.webui_browser_spaces import request_click

    page.control(path=path, method="POST", hold=True, status=503)
    try:
        request_click(page, lambda: page.one("[data-print-picklist]"))
        page.one("[data-pick-loading]", page.t("spaces.ui.req_pick_preparing"))
        assert all(
            not page.one(s).is_enabled()
            for s in ("[data-pick-pdf]", "[data-pick-print]")
        )
        page.capture(
            "preparing-" + page.language, target=page.one("[data-pick-preview]")
        )
        close_preview(page)
    finally:
        page.control()
    assert "2 / 2" in page.one("[data-picked-count]").text


def measure(page, count, custom):
    from tools.webui_browser_spaces import dialog_ready

    button = page.one("[data-print-picklist]")
    page.wait.until(lambda driver: dialog_ready(driver, button) and button.is_enabled())
    before = len(page.events())
    page.driver.execute_script(
        """
        const button = arguments[0];
        let start;
        let loading = null;
        let done;
        window.picklistTiming = new Promise(resolve => { done = resolve; });
        const tick = () => {
            const now = performance.now() - start;
            const pending = document.querySelector('[data-pick-loading]');
            if (loading === null && pending?.offsetHeight) loading = now;
            const error = document.querySelector('[data-pick-preview] [role=alert]')?.innerText;
            if (error || now > 25000) return done({error: error || 'timeout'});
            const paper = document.querySelector('[data-pick-paper][data-rendered="1"] canvas');
            if (paper && !document.querySelector('[data-pick-print]').disabled &&
                !document.querySelector('[data-pick-pdf]').disabled) {
                const render = Number(paper.parentElement.dataset.firstPageMs);
                return requestAnimationFrame(() => done({loading, render, first_page: performance.now() - start}));
            }
            requestAnimationFrame(tick);
        };
        button.addEventListener('click', () => {
            start = performance.now();
            requestAnimationFrame(tick);
        }, {once: true, capture: true});
    """,
        button,
    )
    page.activate(button)
    sample = page.driver.execute_async_script(
        "window.picklistTiming.then(arguments[0]);"
    )
    assert (
        not sample.get("error")
        and sample["loading"] is not None
        and sample["render"] > 0
    ), sample
    responses = [
        e
        for e in page.events()[before:]
        if e["path"].endswith("/picklist/print") and not e["controlled"]
    ]
    assert len(responses) == 1 and responses[0]["status"] == 200, responses
    if count == 100:
        pager = page.one("[data-pick-preview] .q-pagination")
        last = max(
            (b for b in page.visible("button", pager) if b.text.isdigit()),
            key=lambda b: int(b.text),
        )
        number = last.text
        assert int(number) > 1
        page.activate(last)
        page.one(f'[data-pick-paper][data-rendered="{number}"] canvas')
    if count == 2 and not custom:
        page.capture("printed-" + page.language, target=page.one("[data-pick-preview]"))
    close_preview(page)
    assert f"{count} / {count}" in page.one("[data-picked-count]").text
    return dict(
        items=count,
        custom=custom,
        language=page.language,
        api=responses[0]["milliseconds"],
        **{k: round(v, 2) for k, v in sample.items()},
    )


def competing_preview(page):
    """Attach the document to a digital record in this disposable fixture."""

    record = json.loads((page.args.output / "document-record.json").read_text())
    uploaded = page.api.post(
        f"/api/v1/records/{record}/digital-components/upload",
        data={"component_order": "1"},
        files={"file": ("notes.txt", b"Test notes for the archive.", "text/plain")},
    )
    assert uploaded.is_success, (uploaded.status_code, uploaded.text[:300])
    return f"/api/v1/digital-components/{uploaded.json()['id']}/rendition"


def concurrent(page, group, path, save):
    """Use distinct staff sessions. Include the cost of a competing document preview."""
    import httpx
    from tools.check_webui_browser import PASSWORD

    lines = []
    for offset in (0, 50):
        response = page.api.get(
            group, params=dict(scope="staff", limit=50, offset=offset)
        )
        response.raise_for_status()
        lines.extend(
            dict(id=r["id"], version=r["version"]) for r in response.json()["items"]
        )
    assert len(lines) == len({r["id"] for r in lines}) == 100

    with ExitStack() as stack:
        clients = [page.api]
        for email, _ in USERS[1:]:
            api = stack.enter_context(
                httpx.Client(base_url=page.args.api, trust_env=False)
            )
            api.post(
                "/api/v1/auth/login",
                json={
                    "email": email + "@test.invalid",
                    "password": PASSWORD,
                },
            ).raise_for_status()
            api.headers["X-CSRF-Token"] = api.cookies["erms_csrf"]
            clients.append(api)
        jobs = stack.enter_context(ThreadPoolExecutor(len(clients)))

        def run(api, identity, count, start, mixed, trial):
            token = str(uuid4())
            start.wait(timeout=10)
            begin = time.perf_counter()
            document = mixed and identity == 1
            if document:
                headers = {
                    "X-Wathiq-Converted-PDF": token,
                    "X-Request-ID": token,
                    "X-Wathiq-Open-PDF": "1",
                }
                head = api.head(path, headers=headers, timeout=90)
                head.raise_for_status()
                response = api.get(
                    path,
                    timeout=90,
                    headers={
                        "X-Wathiq-Converted-PDF": token,
                        "If-Match": head.headers["etag"],
                    },
                )
            else:
                response = api.post(
                    group + "/picklist/print",
                    timeout=90,
                    json=dict(lines=lines[:count], zone="Asia/Dubai"),
                )
            duration = elapsed(begin)
            assert response.is_success, (identity, response.status_code, response.text[:300])
            assert response.content.startswith(b"%PDF-")
            return dict(
                identity=identity,
                clients=start.parties,
                mixed=mixed,
                document=document,
                trial=trial,
                items=count,
                api=duration,
                custom=False,
                digest=sha256(response.content).hexdigest(),
            )

        for trial in range(1, ROUNDS + 1):
            for count in (SIZES if trial % 2 else reversed(SIZES)):
                for width in (2, 4):
                    for mixed in ((False, True) if count >= 50 else (False,)):
                        start = Barrier(width)
                        futures = [
                            jobs.submit(run, api, user, count, start, mixed, trial)
                            for user, api in enumerate(clients[:width], 1)
                        ]
                        for job in futures:
                            save(job.result())


def check(page):
    """Use both interface languages. Keep the same checked items in each pair."""
    from tools.webui_browser_spaces import request_click

    output = page.args.output
    override = output / "picklist.custom.docx"
    with page.check("Approve the picklist fixture"):
        group = setup(page)
        path = competing_preview(page)
    with (output / "samples.jsonl").open("w") as log:

        def save(sample):
            print(
                json.dumps(dict(sample, load=os.getloadavg()[0])), file=log, flush=True
            )

        for language in ("en", "ar"):
            with page.check("Open the staff picklist in " + language):
                if language != page.language:
                    page.language_change(language, on_settings=False)
                page.activate(
                    page.one("button.erms-nav-link", page.t("spaces.ui.req_heading"))
                )
                page.activate(page.one("[data-staff]"))
                page.activate(
                    page.one(
                        "[data-request-title=staff] bdi.text-weight-bold",
                        "Picklist benchmark",
                    )
                )
            for count in SIZES:
                with page.check(f"Preview {count} items in {language}"):
                    open_size(page, count)
                    if count == 2:
                        check_back(page, group + "/picklist/print")
                    for custom in (
                        (False, True) if language == "en" else (True, False)
                    ):
                        if custom:
                            shutil.copyfile(output / "custom.docx", override)
                        else:
                            override.unlink(missing_ok=True)
                        save(measure(page, count, custom))
                    form = page.one('[data-loan-form="pick"]')
                    request_click(
                        page,
                        lambda: page.button(page.t("spaces.ui.req_route_back"), form),
                    )
                    page.one("[data-request-group]")
                    page.errors()
            request_click(
                page,
                lambda: page.button(
                    page.t("spaces.ui.req_staff"), page.one("[data-request-group]")
                ),
            )
            page.wait.until(lambda _: not page.visible("[data-request-group]"))
        with page.check("Print picklists with two and four users"):
            concurrent(page, group, path, save)


def report(output):
    """Check all PDF pages after the measurements. Preserve slow samples."""
    from pypdf import PdfReader

    samples = [
        json.loads(s) for s in (output / "samples.jsonl").read_text().splitlines()
    ]
    stages = [json.loads(s) for s in (output / "stages.jsonl").read_text().splitlines()]
    import zxingcpp

    expected = 4 * len(SIZES) + ROUNDS * (len(SIZES) + 2) * (2 + 4)
    assert len(samples) == expected and len(stages) == expected - ROUNDS * 4
    pids = {s[k] for s in stages for k in ("prepare_pid", "finish_pid")}
    assert 1 <= len(pids) <= stages[0]["processors"]
    documents = [sample for sample in samples if sample.get("document")]
    assert len(documents) == ROUNDS * 4
    samples = [s for s in samples if not s.get("document")]
    # The API calls can finish in either order. Match each PDF with its own timings.
    pairs = defaultdict(list)
    for stage in stages[4 * len(SIZES) :]:
        pairs[stage["digest"]].append(stage)
    metrics = defaultdict(list)
    reads = []
    for sample, stage in zip(samples, stages, strict=True):
        if "identity" in sample:
            stage = pairs[sample["digest"]].pop(0)
        assert (sample["items"], sample["custom"]) == (stage["items"], stage["custom"])
        pdf = PdfReader(output / stage["file"])
        assert len(pdf.pages) == stage["pages"]
        codes = []
        for page in pdf.pages:
            for args, op in page.get_contents().operations:
                if op == b"Do" and args[0].startswith("/WathiqCode"):
                    image = page.images[args[0]].image
                    assert image.height == 160
                    code = zxingcpp.read_barcode(image.convert("L"))
                    assert (
                        code is not None
                        and code.format == zxingcpp.BarcodeFormat.Code128
                    )
                    codes.append(code.text)
            assert (
                594 < float(page.mediabox.width) < 596
                and 841 < float(page.mediabox.height) < 843
            )
        text = "\n".join(p.extract_text() for p in pdf.pages)
        assert ("Local edition" in text) == sample["custom"]
        assert all(f"PICK-{i:03d}" in text for i in range(1, sample["items"] + 1))
        assert text.count("PICK-") == sample["items"]
        assert codes == [f"PICK-{n:03d}" for n in range(1, sample["items"] + 1)]
        reads.append(dict(file=stage["file"], codes=codes))
        sample.update(stage)
        if "identity" in sample:
            worker = USERS[sample["identity"] - 1][1]
            assert worker in " ".join(text.split()), worker
            label = f"{sample['clients']} clients" + (
                " mixed" if sample["mixed"] else ""
            )
            metrics[label + " API"].append(sample["api"])
            for key in ("api", "prepare_queue", "fill", "queue", "export", "finish_queue", "barcode_pdf"):
                metrics[f"{label} {sample['items']} {key}"].append(sample[key])
        else:
            for metric in (
                "loading",
                "first_page",
                "render",
                "api",
                "first_read",
                "second_read",
                "fill",
                "conversion",
                "queue",
                "export",
                "prepare_queue",
                "finish_queue",
                "barcode_prepare",
                "barcode_pdf",
                "verify",
            ):
                metrics[metric].append(sample[metric])
            metrics["both_reads"].append(stage["first_read"] + stage["second_read"])
            metrics[f"first page {sample['items']}"].append(sample["first_page"])
            if sample["items"] <= 2:
                metrics["small previews"].append(sample["first_page"])

    def stats(values):
        return dict(
            count=len(values),
            median=round(median(values), 2),
            p95=sorted(values)[ceil(0.95 * len(values)) - 1],
            maximum=max(values),
        )

    (output / "barcode-check.json").write_text(json.dumps(reads, indent=2))
    metrics["Competing document API"] = [s["api"] for s in documents]
    goals = [
        s
        for s in samples
        if "first_page" in s and s["first_page"] >= TARGET_MS[s["items"]]
    ]
    slow = [
        s for s in samples + documents if max(s["api"], s.get("first_page", 0)) > 3000
    ]
    missed = [s for s in samples if s["items"] <= 2 and s.get("first_page", 0) >= 1000]
    summary = dict(
        milliseconds={k: stats(v) for k, v in metrics.items()},
        samples=samples,
        documents=documents,
        missed_browser_goals=goals,
        stages=stages,
        over_target=slow,
        missed_small_goal=missed,
        workers=stages[0]["workers"],
        processors=stages[0]["processors"],
    )
    (output / "picklist-results.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(summary["milliseconds"], flush=True)
    print("Small previews at or above one second", missed, flush=True)
    print("Over three seconds", slow, flush=True)
    return int(bool(slow or goals))
