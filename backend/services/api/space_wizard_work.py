"""Create or transfer a Site in one transaction. Report progress between batches."""

import asyncio
import logging
from threading import Event
from time import monotonic

import psycopg
from fastapi import HTTPException
from psycopg.rows import dict_row

from .application_settings import capture_site_export_hours
from .database import database_url, pool
from .site_transfer import run_transfer
from .space_setup import PREFIX, WizardInputs, _review, _setup, refresh_space_statistics

logger = logging.getLogger(__name__)
BATCH_SIZE = 2000


class Interrupted(Exception):
    """Resume the same request when the API starts again."""


def _progress(operation_id, level, processed):
    # Use a short separate transaction. The tree stays private until it is complete.
    with pool.connection() as c:
        c.execute(
            """UPDATE space_operations SET state='running',level=%s,processed=%s
               WHERE id=%s AND state IN ('queued','running')""",
            (level, processed, operation_id),
        )


def _identity(c, work):
    c.execute(
        """SELECT set_config('app.user_id',id::text,true),set_config('app.actor_type','user',true),
                  set_config('app.actor_name',name,true),set_config('app.actor_email',email,true),
                  set_config('app.request_id',%s,true),set_config('app.correlation_id',%s,true),
                  set_config('app.event_source',%s,true)
           FROM users WHERE id=%s""",
        (str(work["request_id"] or ""), str(work["id"]), work["source"], work["requested_by"]),
    )


def _build(c, work, stopping):
    payload = WizardInputs.model_validate(work["inputs"])
    site_id = work["site_id"]
    site, hierarchy = _setup(c, site_id, worker=True)
    review = _review(c, site, hierarchy, payload, work["site_version"])
    processed = 0
    parent = "site"
    for level in review["levels"]:
        count = payload.children_per_parent[level]
        with c.cursor(name="wizard_parents") as parents:
            parents.execute(
                "SELECT id FROM spaces WHERE site_id=%s AND space_type=%s ORDER BY id",
                (site_id, parent),
            )
            while rows := parents.fetchmany(max(1, BATCH_SIZE // count)):
                ids = [row["id"] for row in rows]
                for first in range(1, count + 1, BATCH_SIZE):
                    if stopping.is_set():
                        raise Interrupted()
                    last = min(count, first + BATCH_SIZE - 1)
                    _progress(work["id"], level, processed)
                    batch = c.execute(
                        """INSERT INTO spaces(hierarchy_id,parent_id,space_type,code,name,storage_order,security_level_id)
                           SELECT %s,p,%s,%s || lpad(n::text,greatest(2,length(n::text)),'0'),
                                  %s || ' ' || n,n,%s
                           FROM unnest(%s::bigint[]) p CROSS JOIN generate_series(%s::int,%s::int) n
                           ORDER BY p,n""",
                        (
                            site["hierarchy_id"],
                            level,
                            PREFIX[level],
                            level.title(),
                            payload.security_level_id,
                            ids,
                            first,
                            last,
                        ),
                    )
                    if batch.rowcount != len(ids) * (last - first + 1):
                        raise RuntimeError("Incomplete space batch")
                    processed += batch.rowcount
        parent = level
    if processed != work["total"] or processed != review["total"]:
        raise RuntimeError("Incomplete hierarchy")
    refresh_space_statistics(c, processed)


def process_one(operation_id, stopping):
    # The dedicated connection holds this lock until it closes. A restart releases the lock.
    with psycopg.connect(database_url(), row_factory=dict_row, options="-c timezone=UTC") as c:
        if not c.execute(
            "SELECT pg_try_advisory_lock(hashtextextended(%s,151)) AS ok", (str(operation_id),)
        ).fetchone()["ok"]:
            return False
        work = c.execute(
            """UPDATE space_operations SET state='running',processed=0,level=NULL
               WHERE id=%s AND state IN ('queued','running') RETURNING *""",
            (operation_id,),
        ).fetchone()
        if not work:
            return False
        transfer = work["kind"] != "wizard"
        if transfer:
            c.execute("DELETE FROM space_transfer_progress WHERE operation_id=%s", (operation_id,))
        c.commit()
        error = None
        download_hours = None
        site_id = work["site_id"]
        total = work["total"]

        def progress(done, count):
            nonlocal total
            if stopping.is_set():
                raise Interrupted()
            total = count
            # Write progress outside the transfer snapshot. Only the final result changes the request.
            with pool.connection() as report:
                report.execute(
                    """INSERT INTO space_transfer_progress(operation_id,processed,total) VALUES (%s,%s,%s)
                       ON CONFLICT (operation_id) DO UPDATE SET processed=excluded.processed,total=excluded.total""",
                    (operation_id, done, count),
                )

        try:
            if transfer:
                c.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
            _identity(c, work)
            if transfer:
                site_id = run_transfer(c, work, progress)
                if work["kind"] == "export":
                    download_hours = capture_site_export_hours()
            else:
                _build(c, work, stopping)
        except Interrupted:
            raise
        except HTTPException as exc:
            error = {403: "access", 404: "access", 409: "occupied", 412: "changed", 422: "settings"}.get(
                exc.status_code, "failed"
            )
            if transfer and isinstance(exc.detail, dict):
                error = exc.detail.get("code", "failed")
        except Exception:
            logger.exception("Wathiq could not complete the Site operation %s", operation_id)
            error = "failed"
        if error:
            c.rollback()
            site_id = work["site_id"]
        if work["kind"] == "import":
            c.execute("DELETE FROM space_transfer_chunks WHERE operation_id=%s", (operation_id,))
        c.execute(
            """UPDATE space_operations SET state=%s,processed=%s,total=%s,site_id=%s,
                      inputs=CASE WHEN kind='import' THEN '{}'::jsonb ELSE inputs END,
                      level=NULL,error_code=%s,finished_at=statement_timestamp(),notice_due=statement_timestamp(),
                      download_expires_at=statement_timestamp() + %s::bigint * interval '1 hour'
               WHERE id=%s""",
            ("failed" if error else "succeeded", 0 if error else total, total, site_id, error, download_hours, operation_id),
        )
        c.commit()
        if transfer:
            c.execute("DELETE FROM space_transfer_progress WHERE operation_id=%s", (operation_id,))
    return True


def expire_files(c):
    c.execute("""DELETE FROM space_transfer_chunks t USING space_operations w
           WHERE w.id=t.operation_id AND w.kind='export' AND w.download_expires_at<=statement_timestamp()""")


def _tick(stopping):
    with pool.connection() as c:
        if not c.execute("SELECT to_regclass('space_operations') AS ready").fetchone()["ready"]:
            return False
        candidates = c.execute("""SELECT id FROM space_operations WHERE state IN ('queued','running')
               ORDER BY requested_at,id LIMIT 16""").fetchall()
    for row in candidates:
        if stopping.is_set():
            break
        if process_one(row["id"], stopping):
            return True
    return False


class WizardWorker:
    def __init__(self):
        self.stopping = Event()
        self.wake = asyncio.Event()
        self.next_cleanup = 0

    def start(self):
        self.task = asyncio.create_task(self.loop(), name="space-wizard")

    def clean(self):
        with pool.connection() as c:
            if c.execute("SELECT to_regclass('space_operations') AS ready").fetchone()["ready"]:
                expire_files(c)
                c.execute("""DELETE FROM space_transfer_progress p USING space_operations w
                             WHERE p.operation_id=w.id AND w.finished_at IS NOT NULL""")

    async def loop(self):
        while not self.stopping.is_set():
            try:
                if monotonic() >= self.next_cleanup:
                    self.next_cleanup = monotonic() + 300
                    await asyncio.to_thread(self.clean)
                if await asyncio.to_thread(_tick, self.stopping):
                    continue
            except Interrupted:
                return
            except Exception:
                logger.exception("Wathiq will check for unfinished Site requests again")
            try:
                await asyncio.wait_for(self.wake.wait(), timeout=2)
            except TimeoutError:
                pass

    async def stop(self):
        self.stopping.set()
        self.wake.set()
        await self.task
