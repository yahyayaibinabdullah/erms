"""Find whole-group allocations in physical storage order."""
from fastapi import APIRouter, HTTPException, Query
from psycopg.types.json import Jsonb

from .dashboard_visibility import visibility_ctes
from .operation_policy import operation_policy
from .physical_bulk import (
    LIMIT, Group, bounded, check_grouping, check_sources, conflict, movement_inventory,
    owners, scope, selection,
)
from .physical_spaces import Database
from .physical_branches import BLOCKED

router = APIRouter(prefix="/api/v1/physical-spaces", tags=["physical spaces"])

# Each position contains an order and a stable identity. Tied orders cannot join two branches.
RUNS = """WITH RECURSIVE tree AS (
    SELECT s.id,s.space_type,s.site_id,s.hierarchy_id,s.security_level_id,space_active_path(s.id) AS active,
        ARRAY[s.storage_order::bigint,s.id] AS path,ARRAY[false] AS ties
    FROM spaces s WHERE s.id=%(scope)s
    UNION ALL
    SELECT s.id,s.space_type,s.site_id,s.hierarchy_id,s.security_level_id,t.active AND NOT s.deactivated,
        t.path||ARRAY[s.storage_order::bigint,s.id],
        array_append(t.ties,EXISTS(SELECT FROM spaces peer WHERE peer.id>0 AND peer.parent_id=s.parent_id
            AND peer.storage_order=s.storage_order AND peer.id<>s.id))
    FROM tree t JOIN spaces s ON s.parent_id=t.id
), subtree AS MATERIALIZED (
    SELECT t.id FROM tree t WHERE NOT EXISTS (SELECT FROM spaces child WHERE child.parent_id=t.id)
), """ + BLOCKED + """, leaves AS (
    SELECT t.*,cfg.box_usage,cfg.box_limit,CASE WHEN t.space_type='slot' THEN 1 ELSE cfg.terminal_limit END AS capacity,
        sl.level_number AS ceiling,
        t.active AND t.space_type=h.levels[cardinality(h.levels)]
        AND b.id IS NULL AS empty,b.occupied
    FROM tree t JOIN subtree u ON u.id=t.id LEFT JOIN blocked b ON b.id=t.id
    JOIN space_sites cfg ON cfg.id=t.site_id JOIN space_hierarchies h ON h.id=t.hierarchy_id
    JOIN security_levels sl ON sl.id=t.security_level_id
), adjacent AS (
    SELECT l.*,lag(path) OVER w AS prev,lag(ties) OVER w AS prev_ties,row_number() OVER w AS seq FROM leaves l WINDOW w AS (ORDER BY path)
), places AS MATERIALIZED (
    SELECT id,space_type,box_usage,box_limit,capacity,ceiling,active,empty,occupied,seq,coalesce(path[pos]=prev[pos]+1 AND NOT ties[(pos+1)/2] AND NOT prev_ties[(pos+1)/2] AND NOT EXISTS (
        SELECT FROM generate_series(pos+2,cardinality(path),2) rest WHERE path[rest]<>1),false) AS follows
    FROM adjacent a LEFT JOIN LATERAL (
        SELECT i AS pos FROM generate_series(1,least(cardinality(path),cardinality(prev)),2) i
        WHERE path[i+1]<>prev[i+1] ORDER BY i LIMIT 1
    ) divergence ON true
), demand AS MATERIALIZED (
    SELECT d.*,row_number() OVER (ORDER BY ord) AS n FROM jsonb_to_recordset(%(demand)s)
      AS d(ord int,kind text,id bigint,code text,load int,members int,ceiling int)
), demand_order AS (
    SELECT d.*,row_number() OVER(ORDER BY ceiling DESC,load DESC,ord) AS pos FROM demand d
), requirements AS MATERIALIZED (
    SELECT array_agg(load ORDER BY pos) AS loads, array_agg(ceiling ORDER BY pos) AS levels,
           bool_and(kind='box') AS boxed, bool_or(kind='box') AS any_box,
           max(members) FILTER (WHERE kind='box') AS members
    FROM demand_order
), segments AS (
    SELECT p.*,sum((NOT p.follows OR NOT p.empty OR p.capacity IS NULL)::integer) OVER (ORDER BY seq) AS segment
    FROM places p
), candidates AS (
    SELECT p.*,array_agg(id) OVER nearby AS space_ids,array_agg(ceiling) OVER nearby AS ceilings
    FROM segments p WHERE empty AND capacity IS NOT NULL
    WINDOW nearby AS (PARTITION BY segment ORDER BY seq ROWS BETWEEN CURRENT ROW AND %(ahead)s FOLLOWING)
), attempts AS (
    SELECT p.*,CASE WHEN p.space_type='slot' THEN
        CASE WHEN r.boxed AND p.box_usage<>'not_used' AND r.members<=p.box_limit
                  AND cardinality(p.ceilings)=cardinality(r.levels)
                  AND r.levels[1]<=ANY(p.ceilings) THEN
            physical_pack_run(array_fill(1,ARRAY[cardinality(r.levels)]),r.levels,p.ceilings,1) END
        WHEN (NOT r.any_box OR (p.box_usage<>'not_used' AND r.members<=p.box_limit))
             AND (r.boxed OR p.box_usage<>'required') THEN
            physical_pack_run(r.loads,r.levels,p.ceilings,p.capacity)
        END AS bins
    FROM candidates p CROSS JOIN requirements r WHERE %(first)s::bigint IS NULL OR p.id=%(first)s
    ORDER BY p.segment,p.seq OFFSET 0
), page AS MATERIALIZED (
    SELECT * FROM attempts WHERE bins IS NOT NULL ORDER BY segment,seq LIMIT %(limit)s OFFSET %(offset)s
), frame_rows AS MATERIALIZED (
    SELECT id,active,occupied,empty,seq FROM places WHERE %(layout)s AND space_type='slot'
    AND seq BETWEEN (SELECT greatest(1,min(seq)-2) FROM page)
                AND (SELECT greatest(1,min(seq)-2)+39 FROM page)
), frame AS (
    WITH RECURSIVE claims AS MATERIALIZED (
        SELECT x.space_id,x.aggregation_id FROM by_space x JOIN frame_rows f ON f.id=x.space_id
        UNION ALL SELECT h.destination,h.item_id FROM physical_move_holds h
            JOIN frame_rows f ON f.id=h.destination WHERE h.kind='aggregation'
    ), candidate_ids AS MATERIALIZED (SELECT DISTINCT aggregation_id AS id FROM claims),
    """ + visibility_ctes(candidate_resource="aggregations",ordinary_access=True) + """,
    restricted AS (SELECT DISTINCT c.space_id FROM claims c LEFT JOIN authorized_aggregations a
        ON a.id=c.aggregation_id WHERE a.id IS NULL)
    SELECT jsonb_agg(jsonb_build_object('id',f.id,'address',space_full_address(f.id),
        'state',CASE WHEN r.space_id IS NOT NULL THEN 'unknown' WHEN NOT f.active THEN 'inactive'
                     WHEN f.occupied THEN 'occupied' WHEN f.empty THEN 'available' ELSE 'reserved' END)
        ORDER BY f.seq) AS cells
    FROM frame_rows f LEFT JOIN restricted r ON r.space_id=f.id
) SELECT p.id AS start_id,CASE WHEN %(layout)s AND p.seq=(SELECT min(seq) FROM page)
    THEN (SELECT cells FROM frame) END AS cells,
    p.space_type,array_agg(p.space_ids[p.bins[d.pos]] ORDER BY p.bins[d.pos],d.ord) AS ordered,array_agg(p.space_ids[p.bins[d.pos]] ORDER BY d.ord) AS targets,
    jsonb_agg(jsonb_build_object('kind',d.kind,'id',d.id,'code',d.code,'destination_id',p.space_ids[p.bins[d.pos]],
        'address',space_full_address(p.space_ids[p.bins[d.pos]]),
        'required',CASE WHEN p.space_type='slot' THEN 1 ELSE d.load END,'capacity',p.capacity) ORDER BY d.ord) AS mappings
    FROM page p CROSS JOIN demand_order d GROUP BY p.id,p.seq,p.space_type ORDER BY p.seq"""


def recommendation_inventory(c, group):
    """Read the selected boxes and their members before the placement calculation."""
    keys = selection(c, group)
    box_ids = sorted(k for kind, k in keys if kind == "box")
    ids = {k for kind, k in keys if kind == "aggregation"}
    boxes = {}
    if box_ids:
        rows = c.execute("""WITH selected_boxes AS MATERIALIZED (
                SELECT id,code,current_space_id,assigned_space_id,site_id
                FROM physical_boxes WHERE id=ANY(%s) AND replaced_by_id IS NULL
                  AND (site_id IS NOT NULL OR physical_box_role_access(
                       registering_role_id,'aggregation.location.change'))
            ), required_places AS (
                SELECT coalesce(current_space_id,site_id) AS place FROM selected_boxes
                UNION SELECT assigned_space_id FROM selected_boxes
            ), denied AS (
                SELECT FROM required_places p LEFT JOIN spaces s ON s.id=p.place
                WHERE p.place IS NOT NULL AND (s.id IS NULL
                   OR space_site_access(s.site_id,'aggregation.location.change') IS NOT TRUE)
            )
            SELECT id,code,NOT EXISTS(SELECT FROM denied) AS allowed FROM selected_boxes""",
            (box_ids,)).fetchall()
        if len(rows) != len(box_ids):
            raise HTTPException(404, detail="Box not found")
        if not rows[0]["allowed"]:
            raise HTTPException(404, detail="Box or space not found")
        boxes = {row["id"]: row for row in rows}
        members = c.execute("""SELECT id FROM aggregations
            WHERE current_box_id=ANY(%s) OR assigned_box_id=ANY(%s)
            ORDER BY id LIMIT %s""", (box_ids, box_ids, LIMIT + 1)).fetchall()
        ids.update(row["id"] for row in members)
    bounded(len(boxes) + len(ids))
    units = movement_inventory(c, sorted(ids), audit=True) if ids else {}
    check_sources(c, units, locked=False)
    check_grouping(group, keys, boxes)
    return keys, boxes, units


# An explicit selection replaces inheritance on that side only. Keep the
# carrier until we count distinct physical units for each destination.
DEMAND = """WITH RECURSIVE supplied AS MATERIALIZED (
    SELECT * FROM jsonb_to_recordset(%s) AS d(ord int,id bigint,side text)
), moving(ord,id,side) AS (
    SELECT ord,id,side FROM supplied
    UNION
    SELECT m.ord,a.id,m.side FROM moving m JOIN aggregations a ON a.parent_aggregation_id=m.id
    WHERE CASE m.side WHEN 'current' THEN a.current_space_id IS NULL AND a.current_box_id IS NULL
                      ELSE a.assigned_space_id IS NULL END
      AND NOT EXISTS(SELECT FROM supplied d WHERE d.id=a.id AND d.side=m.side)
), items AS MATERIALIZED (
    SELECT a.id,a.security_level_id,a.medium,a.current_space_id,a.assigned_space_id,a.current_box_id
    FROM aggregations a WHERE a.id=ANY(ARRAY(SELECT DISTINCT id FROM moving))
      AND disposition_private.physical_item_remaining('aggregations',a.id)
), contents AS MATERIALIZED (
    SELECT id,aggregation_id,security_level_id,medium FROM records
    WHERE aggregation_id=ANY(ARRAY(SELECT id FROM items))
), page_aggregation_ids AS (SELECT id FROM items),
page_record_ids AS (SELECT id FROM contents),
""" + visibility_ctes(page_access=True, restrict_grant_sources=True) + """,
visible AS (
    SELECT NOT EXISTS(SELECT id FROM page_record_ids EXCEPT SELECT id FROM authorized_records)
       AND NOT EXISTS(SELECT id FROM page_aggregation_ids EXCEPT SELECT id FROM authorized_aggregations) AS ok
), levels AS (
    SELECT id,security_level_id FROM items WHERE medium<>'digital'
    UNION ALL
    SELECT aggregation_id,security_level_id FROM contents
    WHERE medium<>'digital' AND disposition_private.physical_item_remaining('records',id)
), ceilings AS (
    SELECT l.id,max(sl.level_number) AS ceiling FROM levels l
    JOIN security_levels sl ON sl.id=l.security_level_id GROUP BY l.id
), distinct_items AS (
    SELECT DISTINCT ord,id FROM moving
)
SELECT m.ord,(SELECT ok FROM visible) AS visible,
    count(a.id) FILTER (WHERE a.medium<>'digital' AND
        (a.current_space_id IS NOT NULL OR a.assigned_space_id IS NOT NULL OR a.current_box_id IS NOT NULL
         OR EXISTS(SELECT FROM supplied s WHERE s.ord=m.ord AND s.id=m.id))) AS load,
    coalesce(max(c.ceiling),0) AS ceiling
FROM distinct_items m LEFT JOIN items a ON a.id=m.id LEFT JOIN ceilings c ON c.id=m.id
GROUP BY m.ord"""


def demand_rows(c, p, boxes, units, owner):
    carriers = sorted(set(owner.values()) | {("box", k) for k in boxes})
    order = {key: i for i, key in enumerate(carriers)}
    supplied = [{"ord": order[key], "id": k, "side": side} for (k, side), key in owner.items()]
    requirements = {}
    if supplied:
        for row in c.execute(DEMAND, (Jsonb(supplied),)).fetchall():
            if not row["visible"]:
                raise HTTPException(403, detail="The movement affects protected contents")
            requirements[row["ord"]] = row
    members = {key: set() for key in carriers}
    for k, unit in units.items():
        for field in ("current_box_id", "assigned_box_id"):
            if unit[field] in boxes:
                members["box", unit[field]].add(k)
    for (k, side), key in owner.items():
        members[key].add(k)
    rows = []
    for i, (kind, k) in enumerate(carriers):
        values = requirements.get(i, {"load": 0, "ceiling": 0})
        code = boxes[k]["code"] if kind == "box" else units[k]["aggregation_number"]
        rows.append(dict(ord=i, kind=kind, id=k, code=code, members=len(members[kind, k]),
                         load=values["load"], ceiling=values["ceiling"]))
    return rows


def runs(c,scope_id,demand,first,limit,offset,layout=False):
    scope(c,scope_id)
    return c.execute(RUNS,dict(scope=scope_id,demand=Jsonb(demand),first=first,ahead=max(0,len(demand)-1),limit=limit,offset=offset,layout=layout)).fetchall()


def check_run(c,p,boxes,units,owner,targets):
    demand = demand_rows(c,p,boxes,units,owner)
    ordered = [targets[d["kind"],d["id"]] for d in demand]
    starts = c.execute("""WITH RECURSIVE path AS (
        SELECT id,id AS leaf,parent_id,ARRAY[storage_order::bigint,id] AS ordering FROM spaces WHERE id=ANY(%s)
        UNION ALL SELECT s.id,p.leaf,s.parent_id,ARRAY[s.storage_order::bigint,s.id]||p.ordering
          FROM path p JOIN spaces s ON s.id=p.parent_id)
        SELECT leaf FROM path WHERE id=%s ORDER BY ordering LIMIT 1""",(ordered,p.recommendation_scope)).fetchone()
    found = runs(c,p.recommendation_scope,demand,starts["leaf"],1,0) if starts else []
    if not found or found[0]["targets"]!=ordered:
        conflict("The selected run is no longer available. Request recommendations again.")
    return found[0]["mappings"]


@router.post("/nodes/{scope_id}/recommendations")
@operation_policy("resource_scoped","aggregation.location.change","aggregation.location.change")
def recommendations(scope_id:int,p:Group,connection:Database,offset:int=Query(0,ge=0),limit:int=Query(10,ge=1,le=50),layout:bool=False):
    scope(connection,scope_id)
    keys,boxes,units = recommendation_inventory(connection,p)
    owner = owners(p,keys,boxes,units)
    demand = demand_rows(connection,p,boxes,units,owner)
    rows = runs(connection,scope_id,demand,None,limit+1,offset,layout)
    cells = rows[0]["cells"] if rows else []
    for row in rows:
        row.pop("cells")
    return {"items":rows[:limit],"has_more":len(rows)>limit,"layout":cells or []}
