"""Manage the worker label of an active person from User details."""
from hashlib import sha256
import re

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import Field

from .authorization_policy import require_audit_view, require_identity_users_admin
from .physical_scan_labels import issue_badge, label_symbols, lock_label, lock_worker
from .physical_spaces import Database
from .schemas import ApiModel


router = APIRouter(prefix="/api/v1/users/{user_id}/worker-badge", tags=["users"])
EVENTS = """entity_type='user' AND entity_id=%s
            AND operation IN ('WORKER_BADGE_ISSUED','WORKER_BADGE_REPLACED')"""


class BadgeVersion(ApiModel):
    version: str = Field(pattern=r"^[0-9a-f]{64}$")


class Replacement(BadgeVersion):
    reason: str = Field(min_length=1, max_length=500)


def version(uid):
    # Detect a change without sending the identifier to the masked view.
    return sha256(uid.bytes).hexdigest()


def read_worker(c, user_id):
    name = lock_worker(c, user_id)
    lock_label(c, "worker", user_id)
    row = c.execute(
        "SELECT identifier FROM physical_scan_labels WHERE kind='worker' AND entity_id=%s AND retired_at IS NULL",
        (user_id,),
    ).fetchone()
    return name, row["identifier"] if row else None


def summary(c, user_id, uid):
    if uid is None:
        return {"issued": False}
    event = c.execute(
        f"SELECT occurred_at FROM event_history WHERE {EVENTS} ORDER BY occurred_at DESC, id DESC LIMIT 1",
        (user_id,),
    ).fetchone()
    return dict(issued=True, suffix=uid.hex[-4:].upper(), version=version(uid),
                issued_at=event["occurred_at"] if event else None)


def checked(c, user_id, expected):
    name, uid = read_worker(c, user_id)
    if (version(uid) if uid else None) != expected:
        raise HTTPException(409, detail={"code": "badge_changed"})
    return name, uid


@router.get("", dependencies=[Depends(require_identity_users_admin)])
def get_badge(user_id: int, connection: Database, response: Response):
    response.headers["Cache-Control"] = "no-store"
    _, uid = read_worker(connection, user_id)
    return summary(connection, user_id, uid)


@router.post("/issue", status_code=201, dependencies=[Depends(require_identity_users_admin)])
def issue(user_id: int, connection: Database):
    checked(connection, user_id, None)
    return summary(connection, user_id, issue_badge(connection, user_id))


@router.post("/code", dependencies=[Depends(require_identity_users_admin)])
def reveal(user_id: int, payload: BadgeVersion, connection: Database, response: Response):
    response.headers["Cache-Control"] = "no-store"
    _, uid = checked(connection, user_id, payload.version)
    return {"payload": "W1-W-" + uid.hex.upper()}


@router.post("/print", dependencies=[Depends(require_identity_users_admin)])
def print_badge(user_id: int, payload: BadgeVersion, connection: Database, response: Response):
    response.headers["Cache-Control"] = "no-store"
    name, uid = checked(connection, user_id, payload.version)
    return label_symbols("worker", uid, dict(code=name, address=None))


@router.post("/replace", dependencies=[Depends(require_identity_users_admin)])
def replace(user_id: int, payload: Replacement, connection: Database):
    reason = payload.reason.strip()
    _, uid = checked(connection, user_id, payload.version)
    if not reason or re.search(r"W1-W-[0-9a-f]{32}", reason, re.I) or uid.hex in reason.lower().replace("-", ""):
        raise HTTPException(422, detail={"code": "badge_reason"})
    connection.execute("UPDATE physical_scan_labels SET retired_at=clock_timestamp() WHERE identifier=%s", (uid,))
    return summary(connection, user_id, issue_badge(connection, user_id, reason))


@router.get("/history", dependencies=[Depends(require_audit_view)])
def history(user_id: int, connection: Database, offset: int = Query(0, ge=0), limit: int = Query(10, ge=1, le=50)):
    rows = connection.execute(
        f"""SELECT id, operation, occurred_at, actor_name, reason FROM event_history
            WHERE {EVENTS} ORDER BY occurred_at DESC, id DESC LIMIT %s OFFSET %s""",
        (user_id, limit + 1, offset),
    ).fetchall()
    return {"items": rows[:limit], "has_more": len(rows) > limit}
