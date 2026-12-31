"""Release a reviewed move and confirm the work in separate transactions."""

from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Literal

from uuid import UUID

import psycopg
from fastapi import APIRouter, HTTPException, Query, Response
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, Field

from . import physical_bulk as bulk, physical_scan_labels as labels
from .application_settings import cache
from .dashboard_visibility import RECIPIENT_AUTHORITY_CTES, visibility_ctes
from .operation_policy import operation_policy
from .physical_placement import _MOVABLE_SITES, _escape_like
from .physical_spaces import Database
from .schemas import ApiModel
from .space_commands import SpaceCommand

router = APIRouter(prefix="/api/v1/physical-spaces/moves", tags=["physical spaces"])
ACTIVE = ("released", "active", "paused")


def fail(key="changed_review", status=409):
    raise HTTPException(status, detail={"message_key": "spaces.ui." + key})


@contextmanager
def translate_conflicts():
    try:
        yield
    except psycopg.errors.CheckViolation as exc:
        bulk.conflict(exc.diag.message_primary)
    except (
        psycopg.errors.UniqueViolation,
        psycopg.errors.SerializationFailure,
        psycopg.errors.DeadlockDetected,
    ):
        fail("mo_conflict")


def route_data(c, ids):
    rows = c.execute(
        """WITH RECURSIVE paths AS (
        SELECT id AS leaf,id,parent_id,ARRAY[id] AS path,ARRAY[storage_order] AS sequence,code::text AS address
        FROM spaces WHERE id=ANY(%s) AND id>0
        UNION ALL SELECT p.leaf,s.id,s.parent_id,s.id||p.path,s.storage_order||p.sequence,s.code||'/'||p.address
        FROM paths p JOIN spaces s ON s.id=p.parent_id
    ) SELECT p.leaf AS id,p.path,p.sequence,s.space_type,c.box_usage,c.terminal_limit,
        p.address FROM paths p JOIN spaces s ON s.id=p.leaf
        JOIN space_sites c ON c.id=p.id WHERE p.parent_id IS NULL""",
        (sorted(ids),),
    ).fetchall()
    return {row["id"]: row for row in rows}


def movement_lines(c, p, boxes, units, targets, owners, inherited):
    """Store exact physical carriers. Keep absent home members off the pickup list."""
    sources = {
        key: boxes[k]["current_space_id"] if kind == "box" else units[k]["effective"]["current_id"]
        for key in targets
        for kind, k in [key]
    }
    ids = set(targets.values()) | {s for s in sources.values() if s and s > 0}
    ids.update(
        n
        for b in boxes.values()
        for n in (b["site_id"] if not b["current_space_id"] else None, b["assigned_space_id"])
        if n
    )
    ids.update(
        a["effective"][k]
        for a in units.values()
        for k in ("current_id", "assigned_id")
        if (a["effective"][k] or 0) > 0
    )
    data = route_data(c, ids)
    lines = {}
    for (kind, k), dest in targets.items():
        d = data[dest]
        source = sources[kind, k]
        position = data.get(source, {})
        item = boxes[k] if kind == "box" else units[k]
        lines[kind, k] = dict(
            kind=kind,
            id=k,
            code=item["code" if kind == "box" else "aggregation_number"],
            source=source,
            source_level=position.get("space_type"),
            origin=position.get("address"),
            source_path=position.get("sequence", []),
            destination=dest,
            address=d["address"],
            target_path=d["sequence"],
            level=d["space_type"],
            limit=1 if d["space_type"] == "slot" else d["terminal_limit"],
            usage=d["box_usage"],
            members=[],
            dependents=[],
            state="pending",
            issue=None,
        )
    for child in inherited:
        if child["tracked"]:
            carrier = owners[child["root"], child["side"]]
            lines[carrier]["dependents"].append(child["id"])
    for k, unit in units.items():
        carrier = owners.get((k, "current")) or owners.get((k, "assigned"))
        if not carrier:
            continue
        lines[carrier]["members"].append(
            dict(
                id=k,
                code=unit["aggregation_number"],
                carry=(k, "current") in owners,
                home=(k, "assigned") in owners,
                origin=data.get(unit["effective"]["current_id"], {}).get("address"),
                pack=p.grouping.get(k),
                old_box=unit["current_box_id"],
                old_home=unit["assigned_box_id"],
            )
        )
    ordered = sorted(lines.values(), key=lambda l: (l["source_path"], l["code"], l["id"]))
    for i, line in enumerate(ordered, 1):
        line["number"] = i
        line["members"].sort(key=lambda m: m["id"])
    if not ordered:
        bulk.conflict("The selection is empty")
    return dict(lines=ordered, paths=sorted({n for row in data.values() for n in row["path"]}))


def order_permissions():
    """Apply the same order access rules to the directory and to conflict details."""
    projection = visibility_ctes(
        candidate_resource="aggregations",
        ordinary_access=True,
        restrict_grant_sources=True,
        movement_items=True,
    )
    return f"""members AS MATERIALIZED (SELECT id AS oid,unnest(units) AS id FROM matches),
        candidate_ids AS MATERIALIZED (SELECT DISTINCT id FROM members),
        {projection}, denied AS MATERIALIZED (
            SELECT oid FROM members LEFT JOIN authorized_aggregations a USING(id) WHERE a.can_move IS NOT TRUE
            UNION SELECT x.oid FROM (SELECT id AS oid,unnest(spaces) AS place FROM matches) x
                LEFT JOIN spaces s ON s.id=x.place LEFT JOIN allowed a ON a.id=s.site_id WHERE a.id IS NULL
            UNION SELECT x.oid FROM (SELECT id AS oid,unnest(boxes) AS box FROM matches) x
                LEFT JOIN physical_boxes b ON b.id=x.box WHERE b.id IS NULL OR (b.site_id IS NULL
                AND NOT EXISTS(SELECT FROM box_roles r WHERE r.id=b.registering_role_id))
        )"""


class Plan(ApiModel):
    proposal: bulk.Assignment
    # Use the review rows only to explain a failed release. Never use them to assign a place.
    reviewed: list[bulk.Mapping] = Field(default_factory=list, max_length=bulk.LIMIT)
    trip_size: int = Field(5, ge=1, le=100)
    fit: list[bulk.Positive] = Field(default_factory=list, max_length=100)
    worker_id: bulk.Positive | None = None
    order_id: bulk.Positive | None = None
    version: bulk.Positive | None = None
    release: bool = True


class Action(ApiModel):
    version: bulk.Positive
    revision: bulk.Positive
    action: Literal[
        "pick",
        "place",
        "pause",
        "resume",
        "report",
        "resolve",
        "cancel",
        "handover",
        "paper",
        "reconcile",
        "replace",
        "expire",
    ]
    numbers: list[bulk.Positive] = Field(default_factory=list, max_length=100)
    worker_id: bulk.Positive | None = None
    trip: bulk.Positive | None = None
    reason: str = Field("", max_length=1000)
    confirmed: bool = False
    sheets_returned: bool = False
    trolley: str = Field("", max_length=120)
    scans: list[str] = Field(default_factory=list, max_length=201)
    destination: bulk.Positive | None = None
    fit: bool = False


def row(c, identity, lock=False):
    order = c.execute(
        """SELECT o.*,u.name AS worker,current_user_id() AS actor FROM physical_move_orders o
        JOIN users u ON u.id=o.worker_id WHERE o.id=%s""" + (" FOR UPDATE OF o" if lock else ""),
        (identity,),
    ).fetchone()
    if not order:
        fail("mo_unavailable", 404)
    access(c, order)
    order["manage"] = c.execute(
        """SELECT bool_and(space_site_access(site_id,'spaces.administer')) AS manage
        FROM (SELECT DISTINCT site_id FROM spaces WHERE id=ANY(%s)) sites""",
        (order["spaces"],),
    ).fetchone()["manage"]
    return order


def access(c, o):
    if c.execute(
        f"""WITH allowed AS MATERIALIZED ({_MOVABLE_SITES})
        SELECT EXISTS(SELECT DISTINCT s.site_id FROM unnest(%s::bigint[]) x(id) LEFT JOIN spaces s USING(id)
            EXCEPT SELECT id FROM allowed) AS denied""",
        (o["spaces"],),
    ).fetchone()["denied"]:
        fail("mo_unavailable", 404)
    if o["units"]:
        bulk.movement_inventory(c, o["units"])
    if (
        o["boxes"]
        and c.execute(
            """WITH box_roles AS MATERIALIZED (SELECT physical_box_roles('aggregation.location.change') AS id)
        SELECT count(*) AS n FROM physical_boxes b WHERE id=ANY(%s)
        AND (b.site_id IS NOT NULL OR b.registering_role_id IN (SELECT id FROM box_roles))""",
            (o["boxes"],),
        ).fetchone()["n"]
        != len(o["boxes"])
    ):
        fail("mo_unavailable", 404)


def evidence(c, o, command, action, **data):
    c.execute(
        """INSERT INTO physical_move_events(order_id,worker_id,command_id,revision,action,evidence)
        VALUES(%s,%s,%s,%s,%s,%s)""",
        (o["id"], o["worker_id"], command.key, o["revision"], action, Jsonb(data)),
    )
    receipt = dict(
        id=o["id"], state=o["state"], version=o["version"], revision=o["revision"], count=len(o["lines"])
    )
    command.finish(receipt)
    return receipt


def protect(c, o):
    lines = o["lines"]
    destinations = sorted({line["destination"] for line in lines if line["state"] != "placed"})
    if c.execute(
        """SELECT item_id FROM physical_move_holds WHERE destination=ANY(%s) AND exclusive LIMIT 1""",
        (destinations,),
    ).fetchone():
        fail("mo_conflict")
    slots = [line["destination"] for line in lines if line["level"] == "slot" and line["state"] != "placed"]
    if len(set(slots)) != len(slots):
        fail("mo_conflict")
    holds = {}
    for line in lines:
        if line["state"] == "placed":
            continue
        dest = line["destination"]
        exclusive = line["level"] == "slot" or line["limit"] is None

        def add(kind, k, place, carried):
            holds[kind, k] = dict(
                kind=kind,
                item=k,
                line=line["number"],
                dest=place,
                exclusive=exclusive,
                transit=carried and line["state"] == "transit",
            )

        if line["kind"] == "box":
            add("box", line["id"], dest, True)
        for member in line["members"]:
            add("aggregation", member["id"], dest, member["carry"])
        for child in line["dependents"]:
            add("aggregation", child, dest, False)
    for k in o["units"]:
        if ("aggregation", k) not in holds and not any(
            k in l["dependents"] or any(m["id"] == k for m in l["members"]) for l in lines
        ):
            holds["aggregation", k] = dict(
                kind="aggregation", item=k, line=0, dest=None, exclusive=False, transit=False
            )
    c.execute(
        """INSERT INTO physical_move_holds(kind,item_id,order_id,line,destination,exclusive,transit)
        SELECT kind,item,%s,line,dest,exclusive,transit FROM jsonb_to_recordset(%s)
        r(kind text,item bigint,line int,dest bigint,exclusive boolean,transit boolean) ORDER BY kind,item""",
        (o["id"], Jsonb(list(holds.values()))),
    )
    if c.execute(
        """SELECT i.id FROM physical_incoming i JOIN spaces s USING(id) JOIN space_sites cfg ON cfg.id=s.site_id
        WHERE i.id=ANY(%s) AND NOT i.exclusive AND cfg.terminal_limit-i.demand<
            (SELECT count(*) FROM physical_space_claims(i.id)) LIMIT 1""",
        (destinations,),
    ).fetchone():
        fail("mo_conflict")


def check_worker(c, worker, spaces, units, boxes):
    if units:
        grants = visibility_ctes(
            candidate_resource="aggregations",
            ordinary_access=True,
            restrict_grant_sources=True,
            movement_items=True,
            shared_authority=True,
        )
        checked = c.execute(
            f"""WITH who AS (SELECT %s::bigint AS member_id)
            SELECT v.n FROM who role_group CROSS JOIN LATERAL (
              WITH RECURSIVE candidate_ids AS MATERIALIZED (SELECT unnest(%s::bigint[]) AS id),
              {RECIPIENT_AUTHORITY_CTES}, {grants}
              SELECT count(*) AS n FROM authorized_aggregations WHERE can_move
            ) v""",
            (worker, units),
        ).fetchone()
        if checked["n"] != len(units):
            fail("mo_worker", 403)
    if not c.execute(
        """WITH sites AS (SELECT DISTINCT site_id FROM spaces WHERE id=ANY(%s)),
        roles AS MATERIALIZED (SELECT role_id FROM user_role_assignments WHERE user_id=%s AND valid_from<=now()
            AND (valid_until IS NULL OR valid_until>now()) AND role_effectively_active(role_id))
        SELECT u.id FROM users u WHERE u.id=%s AND u.status='active' AND u.account_type='person'
          AND user_has_global_privilege(u.id,'aggregation.location.change')
          AND NOT EXISTS (SELECT b.registering_role_id FROM physical_boxes b WHERE b.site_id IS NULL AND b.id=ANY(%s)
              EXCEPT SELECT a.role_id FROM roles a JOIN public.roles r ON r.id=a.role_id
              JOIN profile_privileges pp USING(profile_id) JOIN privileges p ON p.id=pp.privilege_id
              WHERE p.code='aggregation.location.change')
          AND NOT EXISTS (SELECT site_id FROM sites EXCEPT SELECT site_id FROM space_site_grants JOIN roles USING(role_id)
              WHERE permission_code='aggregation.location.change')""",
        (spaces, worker, worker, boxes),
    ).fetchone():
        fail("mo_worker", 403)


def release_plan(c, p, command):
    proposal = p.proposal
    if proposal.mode == "home" or not proposal.review_token:
        fail()
    actor = labels.actor(c)["id"]
    if p.order_id:
        old = row(c, p.order_id, True)
        if old["version"] != p.version or old["state"] != "draft" or old["planner_id"] != actor:
            fail()
    # Keep the outer locks when the validation transaction rolls back.
    keys, boxes, units = bulk.inventory(c, proposal)
    targets = [m.destination_id for m in proposal.mappings] + [m.destination_id for m in proposal.branches]
    if proposal.placement:
        targets.append(proposal.placement.destination_id)
    targets.extend(m.source_id for m in proposal.branches)
    targets.extend([proposal.source_id, proposal.recommendation_scope])
    targets.extend(b[k] for b in boxes.values() for k in ("current_space_id", "assigned_space_id"))
    targets.extend(b["site_id"] for b in boxes.values() if not b["current_space_id"])
    targets.extend(a["effective"][k] for a in units.values() for k in ("current_id", "assigned_id"))
    requested = sorted({k for k in targets if k and k > 0})
    if (
        c.execute(
            f"""WITH allowed AS MATERIALIZED ({_MOVABLE_SITES})
        SELECT count(*) AS n FROM spaces s JOIN allowed a ON a.id=s.site_id WHERE s.id=ANY(%s)""",
            (requested,),
        ).fetchone()["n"]
        != len(requested)
    ):
        fail("mo_unavailable", 404)
    bulk.lock_group(c, targets, boxes, units)
    if bulk.inventory(c, proposal) != (keys, boxes, units):
        fail()
    with c.transaction(force_rollback=True):
        plan = bulk.run_assignment(c, proposal, order=True)
    if plan["review_token"] != proposal.review_token:
        fail()
    lines = plan["lines"]
    if not p.release and proposal.items:
        # Keep the explicit selection for the editor. The physical rows can combine a box and its members.
        selected = {(i.kind, i.id) for i in proposal.items}
        lines[0]["selection"] = [
            dict(kind=r["kind"], id=r["id"], code=r["code"], before=r["before"])
            for r in plan["items"]
            if (r["kind"], r["id"]) in selected
        ]
    unknown = {l["destination"] for l in lines if l["limit"] is None}
    if p.release and unknown != set(p.fit):
        fail("mo_fit")
    spaces = sorted(set(plan["paths"]) | {k for k in targets if k and k > 0})
    worker = p.worker_id or actor
    protected = plan["access"]["units"]
    check_worker(c, worker, spaces, protected, sorted(boxes))
    route = " → ".join(" / ".join(dict.fromkeys(l[k] or "—" for l in lines)) for k in ("origin", "address"))
    terms = " ".join([route] + [l["code"] for l in lines] + [m["code"] for l in lines for m in l["members"]])
    state = "released" if p.release else "draft"
    args = (
        worker,
        state,
        p.trip_size,
        spaces,
        protected,
        sorted(boxes),
        Jsonb(proposal.model_dump(mode="json")),
        Jsonb(lines),
        route,
        terms,
    )
    if p.order_id:
        rec = c.execute(
            """UPDATE physical_move_orders SET worker_id=%s,state=%s,trip_size=%s,spaces=%s,units=%s,boxes=%s,
            proposal=%s,lines=%s,route=%s,terms=%s,updated_at=now(),version=version+1,revision=revision+1
            WHERE id=%s RETURNING *""",
            (*args, p.order_id),
        ).fetchone()
    else:
        rec = c.execute(
            """INSERT INTO physical_move_orders(planner_id,worker_id,state,trip_size,spaces,units,boxes,
            proposal,lines,route,terms) VALUES(current_user_id(),%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            args,
        ).fetchone()
    if p.release:
        protect(c, rec)
    return evidence(c, rec, command, state, lines=lines, trip_size=p.trip_size)


def conflict_rows(c, p):
    """Identify held units and exclusive destinations in a rejected plan."""
    reviewed = p.reviewed or p.proposal.mappings
    if not reviewed:
        return []
    return c.execute(
        f"""WITH RECURSIVE wanted AS MATERIALIZED (
            SELECT kind,id,destination_id FROM jsonb_to_recordset(%s) r(kind text,id bigint,destination_id bigint)
        ), collisions AS MATERIALIZED (
            SELECT w.kind,w.id,h.order_id FROM wanted w JOIN physical_move_holds h
              ON h.kind=w.kind AND h.item_id=w.id
            UNION
            SELECT w.kind,w.id,h.order_id FROM wanted w JOIN physical_move_holds h
              ON h.destination=w.destination_id AND h.exclusive
        ), allowed AS MATERIALIZED ({_MOVABLE_SITES}),
        box_roles AS MATERIALIZED (SELECT physical_box_roles('aggregation.location.change') AS id),
        matches AS MATERIALIZED (
            SELECT id,units,boxes,spaces FROM physical_move_orders
            WHERE id IN (SELECT order_id FROM collisions)
        ), {order_permissions()}
        SELECT kind,id,order_id FROM collisions WHERE NOT EXISTS (SELECT FROM denied WHERE oid=order_id)
        ORDER BY order_id,kind,id""",
        (Jsonb([m.model_dump() for m in reviewed]),),
    ).fetchall()


@router.post("")
@operation_policy("resource_scoped", "aggregation.location.change", "aggregation.location.change")
def submit(p: Plan, connection: Database, command_id: bulk.CommandKey):
    command = SpaceCommand(
        connection, command_id, "move_plan", p.model_dump(mode="json", exclude={"reviewed"})
    )
    if command.previous:
        row(connection, command.previous["id"])
        return command.previous
    try:
        with translate_conflicts(), connection.transaction():
            return release_plan(connection, p, command)
    except HTTPException as exc:
        if exc.status_code == 409 and p.release:
            conflicts = conflict_rows(connection, p)
            if conflicts:
                raise HTTPException(
                    409, detail={"message_key": "spaces.ui.mo_conflict", "conflicts": conflicts}
                ) from exc
        raise


@router.get("")
@operation_policy("resource_scoped", "aggregation.location.change", "aggregation.location.change")
def listing(
    connection: Database,
    q: str = Query("", max_length=200),
    worker: str = Query("", max_length=120),
    worker_id: int | None = Query(None, gt=0),
    worker_options: bool = False,
    mine: bool = False,
    site: str = Query("", max_length=100),
    state: str = "",
    space_id: int | None = None,
    box_id: int | None = None,
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
    sort: Literal["id", "worker", "route", "state", "updated_at", "placed"] = "updated_at",
    descending: bool = True,
    offset: int = Query(0, ge=0),
    limit: int = Query(5, ge=1, le=25),
):
    hours = cache.for_connection(connection)["MOVE_REVIEW_HOURS"]
    params = dict(
        q=_escape_like(q.strip()),
        worker=_escape_like(worker.strip()),
        mine=mine,
        worker_id=worker_id,
        site=site.strip(),
        state=state,
        space=space_id,
        box=box_id,
        start=start,
        end=end,
        limit=limit + int(worker_options),
        offset=offset,
    )
    progress = "jsonb_array_length(jsonb_path_query_array(o.lines,'$[*] ? (@.state == \"placed\")'))"
    order = "m." + sort + (" DESC" if descending else " ASC")
    # Only a progress sort needs the placed count before paging. Read it after access and scope checks.
    if sort == "placed":
        candidates = f"""SELECT v.*, {progress} AS placed
            FROM visible v JOIN physical_move_orders o ON o.id=v.id WHERE NOT %(mine)s OR v.mine"""
    else:
        candidates = "SELECT v.* FROM visible v WHERE NOT %(mine)s OR v.mine"
    route_column = "o.route" if sort == "route" and not worker_options else "NULL::text"
    # Apply access once to both counts and the page. Keep the line data out of the access sets.
    base = f"""WITH RECURSIVE allowed AS MATERIALIZED ({_MOVABLE_SITES}),
        box_roles AS MATERIALIZED (SELECT physical_box_roles('aggregation.location.change') AS id),
        matches AS MATERIALIZED (
            SELECT o.id,o.worker_id,u.name AS worker,o.updated_at,o.state,{route_column} AS route,o.units,o.boxes,o.spaces
            FROM physical_move_orders o JOIN users u ON u.id=o.worker_id
            WHERE (%(worker_id)s::bigint IS NULL OR o.worker_id=%(worker_id)s)
            AND (%(space)s::bigint IS NULL OR o.spaces @> ARRAY[%(space)s::bigint])
            AND (%(box)s::bigint IS NULL OR o.boxes @> ARRAY[%(box)s::bigint])
            AND (%(site)s='' OR o.spaces @> ARRAY[(SELECT id FROM spaces
                 WHERE space_type='site' AND lower(code)=lower(%(site)s))])
            AND (%(start)s::timestamptz IS NULL OR o.updated_at>=%(start)s)
            AND (%(end)s::timestamptz IS NULL OR o.updated_at<%(end)s)
            AND (%(state)s='' OR o.state=%(state)s) AND u.name ILIKE %(worker)s
            AND (%(q)s='%%%%' OR o.terms ILIKE %(q)s OR ('MV-'||lpad(o.id::text,greatest(3,length(o.id::text)),'0')) ILIKE %(q)s)
        ), {order_permissions()}, visible AS MATERIALIZED (
            SELECT m.id,m.worker_id,m.worker,m.updated_at,m.state,m.route,
                   m.worker_id=(SELECT current_user_id()) AS mine
            FROM matches m WHERE NOT EXISTS(SELECT FROM denied WHERE oid=m.id)
        )"""
    if worker_options:
        rows = connection.execute(
            base + """
            SELECT DISTINCT worker_id AS id, worker AS name FROM visible
            WHERE NOT %(mine)s OR mine ORDER BY name,id LIMIT %(limit)s OFFSET %(offset)s""",
            params,
        ).fetchall()
        return {"items": rows[:limit], "has_more": len(rows) > limit}

    rows = connection.execute(
        base + f""", totals AS (
            SELECT count(*) AS all_count, count(*) FILTER (WHERE mine) AS mine_count FROM visible
        ), page AS MATERIALIZED (
            SELECT * FROM ({candidates}) m
            ORDER BY {order},m.id DESC LIMIT %(limit)s OFFSET %(offset)s
        )
        SELECT t.all_count,t.mine_count,m.id,m.worker,m.state,m.updated_at,
               split_part(o.route,' → ',1) AS origin,split_part(o.route,' → ',2) AS destination,
               stats.total,stats.placed,stats.transit,stats.issue,stats.box_count
        FROM totals t LEFT JOIN page m ON true LEFT JOIN physical_move_orders o ON o.id=m.id
        CROSS JOIN LATERAL (
            SELECT count(*) AS total, count(*) FILTER (WHERE line.state='placed') AS placed,
                   count(*) FILTER (WHERE line.state='transit') AS transit,
                   count(*) FILTER (WHERE line.kind='box') AS box_count,
                   bool_or(line.issue IS NOT NULL) AS issue
            FROM jsonb_to_recordset(o.lines) AS line(kind text,state text,issue text)
        ) stats ORDER BY {order},m.id DESC""",
        params,
    ).fetchall()
    counts = dict(all=rows[0]["all_count"], mine=rows[0]["mine_count"])
    if rows[0]["id"] is None:
        rows = []
    now = datetime.now(timezone.utc)
    for entry in rows:
        del entry["all_count"], entry["mine_count"]
        entry["review_due"] = due(entry, hours, now)
    total = counts["mine" if mine else "all"]
    return {"items": rows, "has_more": offset + len(rows) < total, "counts": counts}


def due(o, hours, now):
    return o["state"] in ACTIVE and (now - o["updated_at"]).total_seconds() >= hours * 3600


@router.get("/{key}")
@operation_policy("resource_scoped", "aggregation.location.change", "aggregation.location.change")
def details(
    key: int,
    connection: Database,
    trip: int = Query(1, ge=1),
    page: int = Query(1, ge=1),
    view: Literal["pick", "place", "history"] = "pick",
):
    o = row(connection, key)
    result = {
        k: o[k] for k in ("id", "version", "revision", "worker", "state", "updated_at", "trip_size", "issued")
    }
    lines = o["lines"]
    n = o["trip_size"]
    # Locate the first open issue in pickup order, including issues on later trips.
    problem = next((i for i, line in enumerate(lines) if line["issue"]), None)
    if problem is not None:
        line = lines[problem]
        result["first_issue"] = dict(
            code=line["code"], reason=line["issue"], trip=problem // n + 1, page=problem % n // 5 + 1
        )
    result.update(
        manage=o["manage"],
        review_due=due(o, cache.for_connection(connection)["MOVE_REVIEW_HOURS"], datetime.now(timezone.utc)),
        mine=o["worker_id"] == o["actor"],
        planner=o["planner_id"] == o["actor"],
        trips=(len(lines) + n - 1) // n,
        trip=trip,
        total=len(lines),
        counts={k: sum(l["state"] == k for l in lines) for k in ("pending", "transit", "placed")},
        held=0 if o["state"] not in ACTIVE else sum(l["state"] != "placed" for l in lines),
        mode=o["proposal"]["mode"],
        issue=problem is not None,
    )
    if o["state"] == "draft" and result["planner"]:
        result["worker_id"] = o["worker_id"]
        p = result["proposal"] = o["proposal"]
        keys = {p["source_id"], p["recommendation_scope"], (p.get("placement") or {}).get("destination_id")}
        keys.update(i["destination_id"] for i in p["mappings"] + p["branches"])
        keys.update(i["source_id"] for i in p["branches"])
        result["edit_spaces"] = connection.execute(
            f"""WITH allowed AS MATERIALIZED ({_MOVABLE_SITES}) SELECT s.id,s.name,s.site_id,s.space_type,h.levels,
            s.space_type=h.levels[cardinality(h.levels)] AS is_terminal,space_full_address(s.id) AS address
            FROM spaces s JOIN space_hierarchies h ON h.id=s.hierarchy_id JOIN allowed ON allowed.id=s.site_id WHERE s.id=ANY(%s) ORDER BY s.id""",
            (sorted(k for k in keys if k),),
        ).fetchall()
        result["edit_lines"] = lines if not p["source_id"] else []
    if view == "history":
        events = connection.execute(
            """SELECT e.id,e.revision,e.action,e.occurred_at,u.name AS actor,w.name AS worker,
            e.evidence->>'reason' AS reason,e.evidence->'numbers' AS numbers FROM physical_move_events e
            JOIN users u ON u.id=e.actor_id JOIN users w ON w.id=e.worker_id
            WHERE order_id=%s ORDER BY e.id DESC LIMIT 6 OFFSET %s""",
            (key, (page - 1) * 5),
        ).fetchall()
        return dict(**result, items=events[:5], has_more=len(events) > 5)
    selected = lines[(trip - 1) * n : trip * n]
    if view == "place":
        selected.sort(key=lambda l: (l["target_path"], l["code"], l["id"]))
    return dict(
        **result,
        items=selected[(page - 1) * 5 : page * 5],
        has_more=len(selected) > 5,
        trip_count=len(selected),
    )


def validate_scans(c, actor, p, lines):
    if not p.scans:
        return
    try:
        ids = [UUID(hex=s.strip().split("-")[-1]) for s in p.scans]
    except ValueError:
        fail("mo_scan")
    resolved = c.execute(
        """SELECT identifier,kind,entity_id AS id FROM physical_scan_labels
        WHERE identifier=ANY(%s) AND retired_at IS NULL ORDER BY identifier FOR SHARE""",
        (ids,),
    ).fetchall()
    lookup = {f"W1-{labels.TYPES[r['kind']]}-{r['identifier'].hex.upper()}": r for r in resolved}
    actual = [lookup.get(s.strip().upper()) for s in p.scans]
    if not all(actual):
        fail("mo_scan")
    seen = [(r["kind"], r["id"]) for r in actual[:-1]]
    if p.action == "place":
        expected = [(("space", l["destination"]), (l["kind"], l["id"])) for l in lines]
        pairs = list(zip(seen[::2], seen[1::2]))
        correct = len(seen) == 2 * len(lines) and sorted(pairs) == sorted(expected)
    else:
        correct = sorted(seen) == sorted((l["kind"], l["id"]) for l in lines)
    if (actual[-1]["kind"], actual[-1]["id"]) != ("worker", actor) or not correct:
        fail("mo_scan")
    labels.lock_worker(c, actor)


def confirm_units(c, o, p, lines):
    picking = p.action == "pick"
    if (
        not p.confirmed
        or not lines
        or any(l["issue"] or l["state"] != ("pending" if picking else "transit") for l in lines)
    ):
        fail()
    validate_scans(c, o["actor"], p, lines)
    members = {m["id"]: (m, l) for l in lines for m in l["members"]}
    expected = {
        ("aggregation", k, l["number"], l["destination"], not picking and m["carry"])
        for k, (m, l) in members.items()
    }
    expected.update(
        ("aggregation", k, l["number"], l["destination"], False) for l in lines for k in l["dependents"]
    )
    expected.update(
        ("box", l["id"], l["number"], l["destination"], not picking) for l in lines if l["kind"] == "box"
    )
    holds = c.execute(
        """SELECT kind,item_id,line,destination,transit FROM physical_move_holds
        WHERE order_id=%s AND line=ANY(%s) FOR UPDATE""",
        (o["id"], p.numbers),
    ).fetchall()
    if {tuple(r.values()) for r in holds} != expected:
        fail()
    bulk.set_reason(c, None)
    c.execute("SELECT set_config('app.bulk_storage','authorized',true)")
    # Keep absent assigned members in custody. Only their homes can change.
    permanent = o["proposal"]["mode"] == "relocate"
    for l in lines:
        if l["kind"] == "box":
            box, _ = bulk.box_scope(c, l["id"], {}, lock=True)
            if box["current_space_id"] != (l["source"] if picking else None):
                fail()
            new = dict(
                current_space_id=None if picking else l["destination"],
                assigned_space_id=l["destination"] if permanent and not picking else box["assigned_space_id"],
            )
            bulk.write_box_locations(c, box, new)
    for item in bulk.movement_order(c, members) if members else []:
        k = item["id"]
        m, l = members[k]
        if picking and not m["carry"]:
            continue
        if m["carry"] and bulk.protected_custody(c, k):
            fail()
        box = l["id"] if l["kind"] == "box" else None
        target = {}
        if m["carry"]:
            target.update(current_space_id=None if picking else l["destination"], current_box_id=box)
        if not picking and m["home"]:
            target.update(assigned_space_id=l["destination"], assigned_box_id=box)
        unit = bulk.authorize_unit(c, k, lock=True)
        bulk.unit_change(c, k, target, unit["version"], None)
    if picking:
        c.execute(
            """UPDATE physical_move_holds SET transit=true WHERE order_id=%s AND line=ANY(%s)
            AND (kind='box' OR item_id=ANY(%s))""",
            (o["id"], p.numbers, [k for k, (m, l) in members.items() if m["carry"]]),
        )
    else:
        c.execute("DELETE FROM physical_move_holds WHERE order_id=%s AND line=ANY(%s)", (o["id"], p.numbers))
    for line in lines:
        line["state"] = "transit" if picking else "placed"
        line["trolley"] = p.trolley.strip() if picking else None
    o["state"] = "complete" if all(l["state"] == "placed" for l in o["lines"]) else "active"
    c.execute("SET CONSTRAINTS ALL IMMEDIATE")


def replace_destination(c, o, p, line):
    if not p.destination or not p.confirmed or not line["issue"] or line["state"] == "placed":
        fail()
    dest = bulk.scope(c, p.destination)
    if dest["space_type"] != dest["levels"][-1]:
        fail("terminal_mapping")
    path = route_data(c, {p.destination})[p.destination]
    limit = 1 if path["space_type"] == "slot" else path["terminal_limit"]
    if limit is None and not p.fit:
        fail("mo_fit")
    updated = sorted(set(o["spaces"]) | set(path["path"]))
    check_worker(c, o["worker_id"], updated, o["units"], o["boxes"])
    c.execute("DELETE FROM physical_move_holds WHERE order_id=%s", (o["id"],))
    # Rehearse this placement. A failure also restores all prior holds.
    item = dict(kind=line["kind"], id=line["id"])
    group = {m["id"]: m["pack"] for m in line["members"] if m["pack"]}
    proposal = bulk.Assignment(
        mode=o["proposal"]["mode"],
        items=[item] + [dict(kind="aggregation", id=k) for k in group],
        grouping=group,
        mappings=[dict(**item, destination_id=p.destination)],
    )
    with c.transaction(force_rollback=True):
        bulk.run_assignment(c, proposal)
    line.update(
        destination=p.destination,
        address=path["address"],
        target_path=path["sequence"],
        limit=limit,
        level=path["space_type"],
        usage=path["box_usage"],
        issue=None,
    )
    o["spaces"] = updated
    o["revision"] += 1
    protect(c, o)


def transition(c, o, p, command):
    action = p.action
    numbers = set(p.numbers)
    lines = [l for l in o["lines"] if l["number"] in numbers]
    if o["version"] != p.version or o["revision"] != p.revision or len(lines) != len(p.numbers):
        fail()
    draft = o["state"] == "draft"
    if o["state"] not in ACTIVE and not (draft and action == "cancel"):
        fail()
    manage = o["manage"] and action in (
        "report",
        "resolve",
        "replace",
        "handover",
        "reconcile",
        "expire",
        "cancel",
    )
    if o["actor"] != (o["planner_id"] if draft else o["worker_id"]) and (draft or not manage):
        fail("mo_worker", 403)
    if (
        action in ("cancel", "resolve", "replace", "handover", "report")
        and not p.reason.strip()
        and not draft
    ):
        fail("mo_reason", 422)
    if o["issued"] and action in ("cancel", "replace", "handover") and not p.sheets_returned:
        fail("mo_paper_check")
    old_state = o["state"]
    original = [dict(l) for l in lines]
    bulk.lock_group(c, o["spaces"] + ([p.destination] if p.destination else []), o["boxes"], o["units"])
    access(c, o)
    c.execute("SELECT set_config('app.move_order',%s,true)", (str(o["id"]),))
    if action in ("place", "pick"):
        if o["state"] == "paused":
            fail()
        confirm_units(c, o, p, lines)
    elif action == "pause" and o["state"] != "paused":
        o["state"] = "paused"
    elif action == "resume" and o["state"] == "paused":
        o["state"] = "active"
    elif action in ("report", "resolve") and lines:
        for l in lines:
            if l["state"] == "placed" or bool(l["issue"]) != (action == "resolve"):
                fail()
            l["issue"] = p.reason.strip() if action == "report" else None
    elif action == "handover" and p.confirmed and p.worker_id and p.worker_id != o["worker_id"]:
        check_worker(c, p.worker_id, o["spaces"], o["units"], o["boxes"])
        o.update(worker_id=p.worker_id, state="paused", revision=o["revision"] + 1, issued=[])
    elif action == "replace" and len(lines) == 1:
        replace_destination(c, o, p, lines[0])
        o["issued"] = []
    elif action == "reconcile" and p.sheets_returned and o["issued"]:
        o["issued"] = []
    elif action == "paper" and p.trip and (p.trip - 1) * o["trip_size"] < len(o["lines"]):
        o["issued"] = sorted(set(o["issued"]) | {p.trip})
    elif action in ("cancel", "expire") and p.confirmed:
        if any(l["state"] == "transit" or l["issue"] for l in o["lines"]):
            fail("mo_reconcile")
        if action == "expire" and (
            o["state"] != "released" or o["issued"] or any(l["state"] != "pending" for l in o["lines"])
        ):
            fail("mo_reconcile")
        o.update(state="expired" if action == "expire" else "cancelled", issued=[])
    else:
        fail()
    if o["state"] not in ACTIVE:
        c.execute("DELETE FROM physical_move_holds WHERE order_id=%s", (o["id"],))
    route = " → ".join(
        " / ".join(dict.fromkeys(l[k] or "—" for l in o["lines"])) for k in ("origin", "address")
    )
    o.update(
        c.execute(
            """UPDATE physical_move_orders SET lines=%s,worker_id=%s,state=%s,issued=%s,
        revision=%s,spaces=%s,version=version+1,updated_at=now(),route=%s,terms=replace(terms,route,%s)
        WHERE id=%s RETURNING version""",
            (
                Jsonb(o["lines"]),
                o["worker_id"],
                o["state"],
                o["issued"],
                o["revision"],
                o["spaces"],
                route,
                route,
                o["id"],
            ),
        ).fetchone()
    )
    return evidence(
        c,
        o,
        command,
        action,
        reason=p.reason.strip() or None,
        numbers=p.numbers,
        before=original,
        after=lines,
        was=old_state,
        state=o["state"],
        trip=p.trip,
        scanned=bool(p.scans),
        sheets_returned=p.sheets_returned,
    )


@router.post("/{key}/actions")
@operation_policy("resource_scoped", "aggregation.location.change", "aggregation.location.change")
def act(key: int, p: Action, connection: Database, command_id: bulk.CommandKey):
    with translate_conflicts():
        command = SpaceCommand(
            connection, command_id, "move_action", dict(order=key, **p.model_dump(mode="json"))
        )
        o = row(connection, key, True)
        if command.previous:
            return command.previous
        return transition(connection, o, p, command)


@router.get("/{key}/workers")
@operation_policy("resource_scoped", "aggregation.location.change", "aggregation.location.change")
def workers(
    key: int, connection: Database, q: str = Query(min_length=1, max_length=100), offset: int = Query(0, ge=0)
):
    o = row(connection, key)
    if not q.strip():
        return {"items": [], "has_more": False}
    data = connection.execute(
        """WITH sites AS (SELECT DISTINCT site_id FROM spaces WHERE id=ANY(%s)),
        people AS MATERIALIZED (SELECT id,name FROM users WHERE status='active' AND account_type='person' AND name ILIKE %s),
        assignments AS MATERIALIZED (SELECT user_id,role_id FROM user_role_assignments a JOIN people u ON u.id=a.user_id
            WHERE a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())),
        active AS MATERIALIZED (SELECT r.id AS role_id,r.profile_id FROM roles r JOIN (SELECT DISTINCT role_id FROM assignments) a
            ON a.role_id=r.id WHERE role_effectively_active(r.id)),
        authorized AS MATERIALIZED (SELECT DISTINCT a.user_id FROM assignments a JOIN active USING(role_id)
            JOIN profile_privileges pp USING(profile_id) JOIN privileges p ON p.id=pp.privilege_id
            WHERE p.code='aggregation.location.change'),
        eligible AS (SELECT a.user_id FROM assignments a JOIN active USING(role_id) JOIN space_site_grants g USING(role_id)
          JOIN sites USING(site_id) WHERE g.permission_code='aggregation.location.change'
          GROUP BY a.user_id HAVING count(DISTINCT g.site_id)=(SELECT count(*) FROM sites))
        SELECT u.id,u.name FROM eligible e JOIN authorized USING(user_id) JOIN people u ON u.id=e.user_id
        ORDER BY u.name,u.id LIMIT 6 OFFSET %s""",
        (o["spaces"], _escape_like(q.strip()), offset),
    ).fetchall()
    return dict(items=data[:5], has_more=len(data) > 5)


class Sheet(ApiModel):
    revision: bulk.Positive
    version: bulk.Positive
    trip: bulk.Positive
    zone: str = Field(min_length=1, max_length=100)


@router.post("/{key}/picklist")
@operation_policy("resource_scoped", "aggregation.location.change", "aggregation.location.change")
def picklist(key: int, p: Sheet, command_id: bulk.CommandKey):
    """Release the connection during conversion. Recheck before issuing the sheet."""
    from . import physical_move_sheets as sheets
    from .database import get_consistent_connection

    def read(c, command):
        order = row(c, key, True)
        version = command.previous["version"] if command.previous else p.version
        if (
            (order["revision"], order["version"]) != (p.revision, version)
            or order["state"] not in ("released", "active")
            or order["actor"] != order["worker_id"]
        ):
            fail()
        return order, sheets.snapshot(c, order, p.trip)

    connect = contextmanager(get_consistent_connection)
    inputs = dict(order=key, **p.model_dump(mode="json"))
    with connect() as c:
        _, data = read(c, SpaceCommand(c, command_id, "move_sheet", inputs))
        settings = cache.for_connection(c)
    pdf = sheets.render(data, settings, p.zone)
    with connect() as c:
        command = SpaceCommand(c, command_id, "move_sheet", inputs)
        order, fresh = read(c, command)
        if data != fresh:
            fail()
        if not command.previous:
            transition(
                c, order, Action(revision=p.revision, version=p.version, trip=p.trip, action="paper"), command
            )
    return Response(
        pdf,
        media_type="application/pdf",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f'inline; filename="move-{key}-trip-{p.trip}.pdf"',
            "X-Content-Type-Options": "nosniff",
        },
    )
