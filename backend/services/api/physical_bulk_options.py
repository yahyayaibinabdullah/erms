"""Read one page for a group movement. Do not reserve space during selection."""

import asyncio
import logging
from typing import Annotated, Literal

import anyio
import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from .dashboard_visibility import visibility_ctes
from .entity_localization import preferred_language
from .operation_policy import operation_policy
from .physical_holdings import _locations
from .physical_placement import _LOCATION_CLAIMS, _MOVABLE_SITES, _escape_like
from .physical_spaces import BOX_LIMIT, Database

router = APIRouter(prefix="/api/v1/physical-spaces/bulk", tags=["physical spaces"])
SELECTOR_TIMEOUT_MS = 5000


async def _selector_connection(request: Request, connection: Database):
    """Cancel only this read. Finish cancellation before the pool can reuse the connection."""
    # Keep a shorter database limit. The transaction ends with this request.
    await run_in_threadpool(
        connection.execute,
        """SELECT set_config('statement_timeout', least(nullif(setting::int,0), %s)::text, true)
           FROM pg_settings WHERE name='statement_timeout'""",
        (SELECTOR_TIMEOUT_MS,),
    )
    disconnected = False
    finished = asyncio.Event()

    async def watch():
        nonlocal disconnected
        while (await request.receive())["type"] != "http.disconnect":
            pass
        disconnected = True
        # A disconnect can occur between the language lookup and the page query.
        while not finished.is_set():
            try:
                await asyncio.to_thread(connection.cancel_safe, timeout=1.0)
            except psycopg.Error:
                logging.getLogger(__name__).warning("Selector cancellation failed", exc_info=True)
                return
            try:
                await asyncio.wait_for(finished.wait(), timeout=0.1)
            except TimeoutError:
                continue

    watcher = asyncio.create_task(watch())
    try:
        yield connection
    except psycopg.errors.QueryCanceled as error:
        raise HTTPException(status_code=504, detail="selector_timeout") from error
    finally:
        finished.set()
        if not disconnected:
            watcher.cancel()
        with anyio.CancelScope(shield=True):
            await asyncio.gather(watcher, return_exceptions=True)


SelectorDatabase = Annotated[psycopg.Connection, Depends(_selector_connection, scope="function")]


def page(rows, limit):
    return {"items": rows[:limit], "has_more": len(rows) > limit}


@router.get("/filters")
@operation_policy("relationship_scoped")
def filters(
    connection: SelectorDatabase,
    kind: Literal["site", "security"],
    q: str = Query("", max_length=200),
    selected_id: int | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=25),
):
    fields = (
        "SELECT s.id,s.code,s.name FROM allowed a JOIN spaces s ON s.id=a.id"
        if kind == "site"
        else """SELECT sl.id,sl.code,sl.name FROM security_levels sl
                 WHERE EXISTS (SELECT FROM spaces s JOIN allowed a ON s.site_id=a.id
                               WHERE s.security_level_id=sl.id)"""
    )
    rows = connection.execute(
        f"""WITH allowed AS MATERIALIZED ({_MOVABLE_SITES}), choices AS ({fields})
        SELECT * FROM choices WHERE (%(id)s::bigint IS NULL OR id=%(id)s)
        AND (name ILIKE %(q)s OR code ILIKE %(q)s) ORDER BY code,id
        LIMIT %(limit)s OFFSET %(offset)s""",
        dict(id=selected_id, q=_escape_like(q.strip()), limit=limit + 1, offset=offset),
    ).fetchall()
    return page(rows, limit)


def capacity_ctes(*, planning: bool) -> str:
    """Share the claims and access checks. Keep the search row unchanged."""
    columns = "s.id,s.path,s.ceiling" if planning else "s.id,s.active,s.space_type,s.box_usage"
    return f"""{_LOCATION_CLAIMS},
    all_claims AS MATERIALIZED (
        SELECT space_id,aggregation_id,home,false AS exclusive FROM by_space
        UNION ALL SELECT h.destination,CASE WHEN h.kind='aggregation' THEN h.item_id END,false,h.exclusive
        FROM physical_move_holds h WHERE h.destination=ANY(ARRAY(SELECT id FROM subtree))
    ), candidate_ids AS MATERIALIZED (
        SELECT DISTINCT aggregation_id AS id FROM all_claims WHERE aggregation_id IS NOT NULL
    ),
    {visibility_ctes(candidate_resource="aggregations",ordinary_access=True)},
    claims AS (
        SELECT x.space_id,count(DISTINCT x.aggregation_id) AS used,bool_or(x.home) AS reserved,
               bool_or(x.aggregation_id IS NOT NULL AND a.id IS NULL) AS restricted,bool_or(x.exclusive) AS held
        FROM all_claims x LEFT JOIN authorized_aggregations a ON a.id=x.aggregation_id GROUP BY x.space_id
    ), boxes AS (
        SELECT b.current_space_id AS id,b.code FROM physical_boxes b JOIN subtree s ON s.id=b.current_space_id
        WHERE s.space_type='slot'
        UNION ALL SELECT b.assigned_space_id,NULL FROM physical_boxes b JOIN subtree s ON s.id=b.assigned_space_id
        WHERE s.space_type='slot'
    ), slots AS (SELECT id,max(code) AS code FROM boxes GROUP BY id),
    capacity AS MATERIALIZED (
        SELECT {columns},b.code AS slot_box,(s.space_type<>'slot' AND s.terminal_limit IS NULL AND NOT coalesce(c.held,false) AND NOT coalesce(c.restricted,false)) AS manual_fit,
            CASE WHEN c.restricted THEN NULL
            WHEN c.held THEN 0
            WHEN s.space_type='slot' THEN (b.id IS NULL AND NOT coalesce(c.reserved,false))::int
            ELSE s.terminal_limit-coalesce(c.used,0) END AS available
        FROM subtree s
        LEFT JOIN claims c ON c.space_id=s.id LEFT JOIN slots b ON b.id=s.id
    )"""


# Make the address and the storage order in the same tree traversal.
_TREE = f"""WITH RECURSIVE allowed AS MATERIALIZED ({_MOVABLE_SITES}),
    roots AS MATERIALIZED (
        SELECT s.id,s.code,s.name,s.deactivated,s.storage_order,c.box_usage,c.terminal_limit,
               h.levels,h.levels[cardinality(h.levels)] AS terminal
        FROM allowed a JOIN spaces s USING(id) JOIN space_sites c USING(id)
        JOIN space_hierarchies h ON h.id=s.hierarchy_id
        WHERE (%(site)s::bigint IS NULL OR s.id=%(site)s)
    ), tree(id,site_id,address,sort_path,active) AS (
        SELECT id,id,code::text,ARRAY[storage_order::bigint,id],NOT deactivated FROM roots
        UNION ALL
        SELECT s.id,t.site_id,t.address||'/'||s.code,t.sort_path||ARRAY[s.storage_order::bigint,s.id],
               t.active AND NOT s.deactivated
        FROM tree t JOIN spaces s ON s.parent_id=t.id
    ), subtree AS MATERIALIZED (
        SELECT t.id,s.space_type,t.active,r.box_usage,r.terminal_limit FROM tree t JOIN spaces s USING(id)
        JOIN roots r ON r.id=t.site_id WHERE s.space_type=r.terminal
    ), {capacity_ctes(planning=False)}, free(id) AS (
        SELECT c.id FROM capacity c
        WHERE %(destination)s AND c.active AND (c.available>0 OR c.manual_fit)
          AND (NOT %(loose)s OR (c.space_type<>'slot' AND c.box_usage<>'required'))
          AND (NOT %(boxed)s OR c.box_usage<>'not_used')
        UNION
        SELECT s.parent_id FROM free f JOIN spaces s ON s.id=f.id WHERE s.parent_id IS NOT NULL
    )"""


@router.get("/spaces")
@operation_policy("relationship_scoped")
def search_spaces(
    connection: SelectorDatabase,
    request: Request,
    destination: bool,
    q: str = Query("", max_length=200),
    site_id: int | None = None,
    kind: str | None = None,
    ceiling_id: int | None = None,
    loose: bool = False,
    boxed: bool = False,
    offset: int = Query(0, ge=0),
    limit: int = Query(5, ge=1, le=5),
):
    if not (q.strip() or kind or ceiling_id):
        return page([], limit)
    params = dict(
        q=_escape_like(q.strip()),
        empty=not q.strip(),
        kind=kind,
        site=site_id,
        ceiling=ceiling_id,
        destination=destination,
        loose=loose,
        boxed=boxed,
        lang=preferred_language(connection, request),
        limit=limit + 1,
        offset=offset,
    )
    rows = connection.execute(
        _TREE + """, hits AS MATERIALIZED (
        SELECT t.id,t.site_id,s.parent_id,s.code,s.space_type,t.active,t.address,t.sort_path,
               coalesce(label.name,s.name) AS name,s.security_level_id,r.box_usage,
               r.levels[array_position(r.levels,s.space_type)+1] AS child_type,
               s.space_type=r.terminal AS is_terminal
        FROM tree t JOIN roots r ON r.id=t.site_id JOIN spaces s ON s.id=t.id
        CROSS JOIN LATERAL (SELECT coalesce(s.translations->%(lang)s,
            s.translations->split_part(%(lang)s,'-',1))->>'name' AS name) label
        WHERE (NOT %(destination)s OR t.id IN (SELECT id FROM free))
          AND (%(kind)s::text IS NULL OR s.space_type=%(kind)s)
          AND (%(ceiling)s::bigint IS NULL OR s.security_level_id=%(ceiling)s)
          AND (%(empty)s OR t.address ILIKE %(q)s OR s.name ILIKE %(q)s OR label.name ILIKE %(q)s)
        ORDER BY t.sort_path LIMIT %(limit)s OFFSET %(offset)s
    ), page_capacity AS MATERIALIZED (
        SELECT id,available,slot_box FROM capacity WHERE id=ANY(ARRAY(SELECT id FROM hits))
    ) SELECT h.*,sl.name AS ceiling,c.available,c.slot_box,
        (SELECT count(*) FROM spaces s WHERE s.parent_id=h.id) AS child_count
        FROM hits h JOIN security_levels sl ON sl.id=h.security_level_id LEFT JOIN page_capacity c ON h.id=c.id
        ORDER BY h.sort_path""",
        params,
    ).fetchall()
    return page(rows, limit)


_BOXES = f"""WITH RECURSIVE allowed AS MATERIALIZED ({_MOVABLE_SITES}),
    movement_roles AS MATERIALIZED (SELECT physical_box_roles('aggregation.location.change') AS id),
    eligible AS (
        SELECT b.id,b.code,b.current_space_id,b.assigned_space_id,b.site_id
        FROM physical_boxes b
        LEFT JOIN spaces curr ON curr.id=b.current_space_id LEFT JOIN spaces home ON home.id=b.assigned_space_id
        WHERE b.replaced_by_id IS NULL
          AND NOT EXISTS(SELECT FROM physical_move_holds h WHERE h.kind='box' AND h.item_id=b.id)
          AND (curr.id IS NULL OR curr.site_id IN (SELECT id FROM allowed))
          AND (home.id IS NULL OR home.site_id IN (SELECT id FROM allowed))
          AND (b.site_id IS NOT NULL OR b.registering_role_id IN (SELECT id FROM movement_roles))
          AND (curr.id IS NOT NULL OR b.site_id IS NULL OR b.site_id IN (SELECT id FROM allowed))
          AND (%(site)s::bigint IS NULL OR coalesce(curr.site_id,b.site_id,home.site_id)=%(site)s)
    )"""


def boxes(connection, params, branch, waiting):
    if branch is not None:
        # Return the immediate children on paths to accessible boxes.
        return connection.execute(
            _BOXES + """, paths(id) AS (
            SELECT current_space_id FROM eligible WHERE current_space_id IS NOT NULL
            UNION SELECT s.parent_id FROM paths p JOIN spaces s USING(id) WHERE s.parent_id IS NOT NULL
        ), children AS (
            SELECT s.id,s.code,coalesce(s.translations->%(lang)s->>'name',s.name) AS name,
                   s.space_type,s.storage_order,s.space_type=h.levels[cardinality(h.levels)] AS is_terminal
            FROM paths p JOIN spaces s USING(id) JOIN space_hierarchies h ON h.id=s.hierarchy_id
            WHERE s.parent_id IS NOT DISTINCT FROM %(branch)s::bigint
            UNION ALL SELECT 0,'','','waiting',-1,true WHERE %(branch)s::bigint IS NOT DISTINCT FROM %(site)s::bigint
            AND EXISTS(SELECT FROM eligible WHERE current_space_id IS NULL)
        ) SELECT * FROM children ORDER BY storage_order,id LIMIT %(limit)s OFFSET %(offset)s""",
            dict(params, branch=branch or None),
        ).fetchall()
    condition = (
        "current_space_id IS NULL"
        if waiting
        else "current_space_id=%(place)s" if params["place"] is not None else "code ILIKE %(q)s"
    )
    return connection.execute(
        _BOXES + f""", chosen AS MATERIALIZED (
        SELECT * FROM eligible WHERE {condition} ORDER BY code,id LIMIT %(limit)s OFFSET %(offset)s
    ), members AS MATERIALIZED (
        SELECT b.id AS box_id,a.id FROM chosen b JOIN aggregations a ON a.current_box_id=b.id OR a.assigned_box_id=b.id
    ), candidate_ids AS MATERIALIZED (SELECT DISTINCT id FROM members),
    {visibility_ctes(candidate_resource="aggregations",ordinary_access=True)},
    counts AS (
        SELECT m.box_id,count(*) AS used,bool_or(v.id IS NULL) AS restricted
        FROM members m LEFT JOIN authorized_aggregations v USING(id) GROUP BY m.box_id
    )
    SELECT 'box' AS kind,b.id,b.code,{BOX_LIMIT} AS capacity,
        CASE WHEN NOT c.restricted OR c.box_id IS NULL THEN coalesce(c.used,0) END AS used
    FROM chosen b LEFT JOIN counts c ON c.box_id=b.id ORDER BY b.code,b.id""",
        params,
    ).fetchall()


def aggregations(connection, params):
    if (
        params["parent"] is not None
        and not connection.execute(
            "SELECT current_user_can_view_aggregation(%s) AS ok", (params["parent"],)
        ).fetchone()["ok"]
    ):
        return []
    if params["parent"] is not None:
        condition = "a.parent_aggregation_id=%(parent)s"
    elif params["classification"] is not None:
        condition = """a.parent_aggregation_id IS NULL AND a.classification_id=%(classification)s AND EXISTS (
            SELECT FROM classifications cl JOIN classification_schemes cs ON cs.id=cl.classification_scheme_id
            WHERE cl.id=a.classification_id AND cl.is_terminal AND cs.date_published<=now())"""
    else:
        condition = "(a.title ILIKE %(q)s OR a.aggregation_number ILIKE %(q)s)"
    # A child can inherit a different source on each side. Resolve both before paging.
    return connection.execute(
        f"""WITH RECURSIVE allowed AS MATERIALIZED ({_MOVABLE_SITES}),
        permitted_roles AS MATERIALIZED (SELECT physical_box_roles('aggregation.location.change') AS id),
        candidate_ids AS MATERIALIZED (
            SELECT a.id FROM aggregations a
            WHERE a.medium IN ('physical','mixed') AND a.disposition_status<>10 AND {condition}
              AND disposition_private.physical_item_remaining('aggregations',a.id)
        ), {visibility_ctes(candidate_resource="aggregations",ordinary_access=True,movement_items=True)},
        origin(id,parent,current_id,assigned_id,carrier) AS (
            SELECT a.id,a.parent_aggregation_id,a.current_space_id,a.assigned_space_id,a.current_box_id
            FROM authorized_aggregations v JOIN aggregations a USING(id) WHERE v.can_move
            UNION ALL
            SELECT o.id,a.parent_aggregation_id,
                CASE WHEN o.carrier IS NULL THEN coalesce(o.current_id,a.current_space_id) ELSE o.current_id END,
                coalesce(o.assigned_id,a.assigned_space_id),
                CASE WHEN o.current_id IS NULL THEN coalesce(o.carrier,a.current_box_id) ELSE o.carrier END
            FROM origin o JOIN aggregations a ON a.id=o.parent
            WHERE o.assigned_id IS NULL OR (o.current_id IS NULL AND o.carrier IS NULL)
        ), chosen AS MATERIALIZED (
            SELECT a.id,a.aggregation_number AS code,a.title,a.medium
            FROM origin o JOIN aggregations a ON a.id=o.id
            LEFT JOIN spaces curr ON curr.id=o.current_id AND o.current_id>0
            LEFT JOIN spaces home ON home.id=o.assigned_id AND o.assigned_id>0
            LEFT JOIN physical_boxes b ON b.id=o.carrier AND o.current_id IS NULL
            WHERE (o.parent IS NULL OR (o.assigned_id IS NOT NULL AND (o.current_id IS NOT NULL OR o.carrier IS NOT NULL)))
              AND NOT EXISTS(SELECT FROM physical_move_holds h WHERE h.kind='aggregation' AND h.item_id=a.id)
              AND (curr.id IS NULL OR curr.site_id IN (SELECT id FROM allowed))
              AND (home.id IS NULL OR home.site_id IN (SELECT id FROM allowed))
              AND (b.id IS NULL OR b.site_id IN (SELECT id FROM allowed)
                   OR (b.site_id IS NULL AND b.registering_role_id IN (SELECT id FROM permitted_roles)))
              AND (%(site)s::bigint IS NULL OR coalesce(curr.site_id,b.site_id,home.site_id)=%(site)s)
            ORDER BY a.aggregation_number,a.id LIMIT %(limit)s OFFSET %(offset)s
        ) SELECT 'aggregation' AS kind,p.* FROM chosen p ORDER BY code,id""",
        params,
    ).fetchall()


@router.get("/units")
@operation_policy("relationship_scoped")
def units(
    connection: SelectorDatabase,
    request: Request,
    kind: Literal["box", "aggregation"],
    q: str = Query("", max_length=200),
    site_id: int | None = None,
    classification_id: int | None = None,
    parent_id: int | None = None,
    branch_id: int | None = None,
    space_id: int | None = None,
    waiting: bool = False,
    offset: int = Query(0, ge=0),
    limit: int = Query(5, ge=1, le=6),
):
    """Use one search or browse criterion. The Site alone does not start a search."""
    modes = [
        bool(q.strip()),
        *(
            [branch_id is not None, space_id is not None, waiting]
            if kind == "box"
            else [classification_id is not None, parent_id is not None]
        ),
    ]
    if sum(modes) != 1:
        return page([], limit)
    params = dict(
        q=_escape_like(q.strip()),
        site=site_id,
        classification=classification_id,
        parent=parent_id,
        place=space_id,
        lang=preferred_language(connection, request),
        offset=offset,
        limit=limit + 1,
    )
    if kind == "box":
        rows = boxes(connection, params, branch_id, waiting)
        if branch_id is not None:
            return dict(page(rows, limit), nodes="location")
    else:
        rows = aggregations(connection, params)
    result = page(rows, limit)
    _locations(connection, result["items"], params["lang"])
    return result
