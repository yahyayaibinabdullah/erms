"""Find whole-group allocations in physical storage order."""
from fastapi import APIRouter, HTTPException, Query
from psycopg.types.json import Jsonb

from .dashboard_visibility import visibility_ctes
from .operation_policy import operation_policy
from .physical_bulk import Group, conflict, inventory, owners, scope
from .physical_spaces import Database

router = APIRouter(prefix="/api/v1/physical-spaces", tags=["physical spaces"])

# Each position contains an order and a stable identity. Tied orders cannot join two branches.
RUNS = """WITH RECURSIVE tree AS (
    SELECT s.id,s.space_type,s.site_id,s.hierarchy_id,s.security_level_id,space_active_path(s.id) AS active,
        ARRAY[s.storage_order::bigint,s.id] AS path,ARRAY[false] AS ties
    FROM spaces s WHERE s.id=%(scope)s
    UNION ALL
    SELECT s.id,s.space_type,s.site_id,s.hierarchy_id,s.security_level_id,t.active AND NOT s.deactivated,
        t.path||ARRAY[s.storage_order::bigint,s.id],
        array_append(t.ties,EXISTS(SELECT FROM spaces peer WHERE peer.parent_id=s.parent_id
            AND peer.storage_order=s.storage_order AND peer.id<>s.id))
    FROM tree t JOIN spaces s ON s.parent_id=t.id
), leaves AS (
    SELECT t.*,cfg.box_usage,cfg.box_limit,CASE WHEN t.space_type='slot' THEN 1 ELSE cfg.terminal_limit END AS capacity,
        sl.level_number AS ceiling,
        t.active AND t.space_type=h.levels[cardinality(h.levels)]
        AND NOT EXISTS (SELECT FROM physical_boxes b WHERE b.current_space_id=t.id OR b.assigned_space_id=t.id)
        AND NOT EXISTS (SELECT FROM physical_space_claims(t.id)) AS empty
    FROM tree t JOIN space_sites cfg ON cfg.id=t.site_id JOIN space_hierarchies h ON h.id=t.hierarchy_id
    JOIN security_levels sl ON sl.id=t.security_level_id
    WHERE NOT EXISTS (SELECT FROM spaces child WHERE child.parent_id=t.id)
), adjacent AS (
    SELECT l.*,lag(path) OVER w AS prev,lag(ties) OVER w AS prev_ties,row_number() OVER w AS seq FROM leaves l WINDOW w AS (ORDER BY path)
), places AS MATERIALIZED (
    SELECT a.*,coalesce(path[pos]=prev[pos]+1 AND NOT ties[(pos+1)/2] AND NOT prev_ties[(pos+1)/2] AND NOT EXISTS (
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
), segments AS (
    SELECT p.*,sum((NOT p.follows OR NOT p.empty OR p.capacity IS NULL)::integer) OVER (ORDER BY seq) AS segment
    FROM places p
), candidates AS (
    SELECT p.*,array_agg(id) OVER nearby AS space_ids,array_agg(ceiling) OVER nearby AS ceilings
    FROM segments p WHERE empty AND capacity IS NOT NULL
    WINDOW nearby AS (PARTITION BY segment ORDER BY seq ROWS BETWEEN CURRENT ROW AND 99 FOLLOWING)
), attempts AS (
    SELECT p.*,x.bins FROM candidates p CROSS JOIN LATERAL (
        SELECT physical_pack_run(
            array_agg(CASE WHEN p.space_type='slot' THEN 1 ELSE d.load END ORDER BY d.pos),
            array_agg(d.ceiling ORDER BY d.pos),p.ceilings,p.capacity) AS bins
        FROM demand_order d HAVING bool_and(
            CASE WHEN d.kind='box' THEN p.box_usage<>'not_used' AND d.members<=p.box_limit
                ELSE p.space_type<>'slot' AND p.box_usage<>'required' END)
    ) x WHERE (%(first)s::bigint IS NULL OR p.id=%(first)s) AND x.bins IS NOT NULL
), page AS MATERIALIZED (
    SELECT * FROM attempts ORDER BY seq LIMIT %(limit)s OFFSET %(offset)s
) SELECT p.id AS start_id,array_agg(p.space_ids[p.bins[d.pos]] ORDER BY d.ord) AS targets,
    jsonb_agg(jsonb_build_object('kind',d.kind,'id',d.id,'code',d.code,'destination_id',p.space_ids[p.bins[d.pos]],
        'address',space_full_address(p.space_ids[p.bins[d.pos]]),
        'required',CASE WHEN p.space_type='slot' THEN 1 ELSE d.load END,'capacity',p.capacity) ORDER BY d.ord) AS mappings
    FROM page p CROSS JOIN demand_order d GROUP BY p.id,p.seq ORDER BY p.seq"""


def demand_rows(c,p,boxes,units,owner):
    carriers = sorted(set(owner.values()) | {("box",k) for k in boxes})
    supplied = Jsonb([{"id":k,"side":s} for k,s in owner])
    rows = []
    for i,(kind,k) in enumerate(carriers):
        matching = [{"id":u,"side":side} for (u,side),v in owner.items() if v==(kind,k)]
        if not matching:
            rows.append(dict(ord=i,kind=kind,id=k,code=boxes[k]["code"],members=sum(
                1 for a in units.values() if k in (a["current_box_id"],a["assigned_box_id"])),load=0,ceiling=0))
            continue
        values = c.execute("""WITH RECURSIVE supplied AS (
            SELECT * FROM jsonb_to_recordset(%s) AS d(id bigint,side text)
        ), moving(id,side) AS (
            SELECT id,side FROM jsonb_to_recordset(%s) AS d(id bigint,side text)
            UNION SELECT a.id,m.side FROM moving m JOIN aggregations a ON a.parent_aggregation_id=m.id
            WHERE CASE m.side WHEN 'current' THEN a.current_space_id IS NULL AND a.current_box_id IS NULL ELSE a.assigned_space_id IS NULL END
              AND NOT EXISTS(SELECT FROM supplied d WHERE d.id=a.id AND d.side=m.side)
        ), items AS (SELECT DISTINCT a.* FROM moving m JOIN aggregations a ON a.id=m.id
            WHERE disposition_private.physical_item_remaining('aggregations',a.id)),
        levels AS (SELECT a.security_level_id FROM items a WHERE a.medium<>'digital'
            UNION SELECT r.security_level_id FROM items a JOIN records r ON r.aggregation_id=a.id
            WHERE r.medium<>'digital' AND disposition_private.physical_item_remaining('records',r.id)),
        page_aggregation_ids AS (SELECT id FROM items),
        page_record_ids AS (SELECT r.id FROM records r JOIN items a ON r.aggregation_id=a.id),
        """+visibility_ctes(page_access=True)+"""
        SELECT NOT EXISTS(SELECT id FROM page_record_ids EXCEPT SELECT id FROM authorized_records)
            AND NOT EXISTS(SELECT id FROM page_aggregation_ids EXCEPT SELECT id FROM authorized_aggregations) AS visible, (SELECT count(*) FROM items a WHERE a.medium<>'digital' AND
            (a.current_space_id IS NOT NULL OR a.assigned_space_id IS NOT NULL OR a.current_box_id IS NOT NULL OR a.id=ANY(%s))) AS load,
            coalesce((SELECT max(sl.level_number) FROM levels l JOIN security_levels sl ON sl.id=l.security_level_id),0) AS ceiling""",
                           (supplied,Jsonb(matching),[m["id"] for m in matching])).fetchone()
        if not values.pop("visible"):
            raise HTTPException(403,detail="The movement affects protected contents")
        members = {u for u,a in units.items() if kind=="box" and (a["current_box_id"]==k or a["assigned_box_id"]==k)}
        members.update(m["id"] for m in matching)
        code = boxes[k]["code"] if kind=="box" else units[k]["aggregation_number"]
        rows.append(dict(ord=i,kind=kind,id=k,code=code,members=len(members),**values))
    return rows


def runs(c,scope_id,demand,first,limit,offset):
    scope(c,scope_id)
    return c.execute(RUNS,dict(scope=scope_id,demand=Jsonb(demand),first=first,limit=limit,offset=offset)).fetchall()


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
def recommendations(scope_id:int,p:Group,connection:Database,offset:int=Query(0,ge=0),limit:int=Query(10,ge=1,le=50)):
    scope(connection,scope_id)
    keys,boxes,units = inventory(connection,p)
    owner = owners(p,keys,boxes,units)
    demand = demand_rows(connection,p,boxes,units,owner)
    rows = runs(connection,scope_id,demand,None,limit+1,offset)
    return {"items":rows[:limit],"has_more":len(rows)>limit}
