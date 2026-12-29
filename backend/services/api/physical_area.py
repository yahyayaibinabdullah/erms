"""Resolve a group destination to exact storage locations under the Site locks."""

from psycopg.errors import QueryCanceled
from psycopg.types.json import Jsonb

from .physical_bulk import conflict, origins, scope
from .physical_bulk_options import SELECTOR_TIMEOUT_MS, capacity_ctes
from .physical_runs import demand_rows

# Start at the occupied positions. Stop if either path has two siblings
# with the same storage order. Never use a code or ID to resolve a tie.
RELATIVE = """WITH RECURSIVE climb(origin,id,orders,versions) AS (
    SELECT id,id,'{}'::int[],'{}'::bigint[] FROM unnest(%(origins)s::bigint[]) id
    UNION ALL
    SELECT c.origin,s.parent_id,s.storage_order||c.orders,ARRAY[s.id,s.version]||c.versions
    FROM climb c JOIN spaces s ON s.id=c.id
    WHERE s.id<>%(source)s AND s.parent_id IS NOT NULL AND NOT EXISTS (
        SELECT FROM spaces peer WHERE peer.parent_id=s.parent_id AND peer.id>0
            AND peer.storage_order=s.storage_order AND peer.id<>s.id)
), descend(origin,id,orders,versions,depth) AS (
    SELECT origin,%(area)s::bigint,orders,versions,1 FROM climb WHERE id=%(source)s
    UNION ALL
    SELECT d.origin,child.id,d.orders,d.versions,d.depth+1
    FROM descend d CROSS JOIN LATERAL (
        SELECT min(x.id) AS id FROM (
            SELECT s.id,s.deactivated FROM spaces s
            WHERE s.parent_id=d.id AND s.storage_order=d.orders[d.depth] AND s.id>0 LIMIT 2
        ) x HAVING count(*)=1 AND NOT bool_or(x.deactivated)
    ) child WHERE d.depth<=cardinality(d.orders)
)
SELECT d.origin,d.id,d.orders,d.versions FROM descend d JOIN spaces s ON s.id=d.id
WHERE d.depth>cardinality(d.orders) AND s.space_type=%(terminal)s
  AND space_active_path(%(area)s) ORDER BY d.origin"""


# Each carrier uses one position. For a given clearance, a position with
# less capacity cannot improve on the first N positions for N carriers.
# Mark all bins as used because this plan can skip positions. Reject a
# shortage at each clearance before the packer tries alternate positions.
AVAILABLE = f"""WITH RECURSIVE tree(id,site_id,space_type,security_level_id,path) AS (
    SELECT id,site_id,space_type,security_level_id,'{{}}'::bigint[]
    FROM spaces WHERE id=%(area)s AND space_active_path(%(area)s)
    UNION ALL
    SELECT s.id,s.site_id,s.space_type,s.security_level_id,t.path||ARRAY[s.storage_order::bigint,s.id]
    FROM tree t JOIN spaces s ON s.parent_id=t.id
    WHERE t.space_type<>%(terminal)s AND s.id>0 AND NOT s.deactivated
), subtree AS MATERIALIZED (
    SELECT t.id,t.space_type,c.terminal_limit,t.path,l.level_number AS ceiling
    FROM tree t JOIN space_sites c ON c.id=t.site_id
    JOIN security_levels l ON l.id=t.security_level_id WHERE t.space_type=%(terminal)s
), {capacity_ctes(planning=True)},
demand AS MATERIALIZED (
    SELECT d.*,row_number() OVER (ORDER BY ceiling DESC,load DESC,ord) AS pos
    FROM jsonb_to_recordset(%(demand)s) d(ord int,load int,ceiling int)
), ranked AS (
    SELECT id,path,ceiling,available::int,
        row_number() OVER (PARTITION BY ceiling ORDER BY available DESC,path) AS n
    FROM capacity WHERE available>0 AND ceiling>=(SELECT min(ceiling) FROM demand)
), candidates AS MATERIALIZED (
    SELECT * FROM ranked WHERE n<=%(count)s
), required AS (
    SELECT ceiling,sum(sum(load)) OVER (ORDER BY ceiling DESC) AS minimum
    FROM demand GROUP BY ceiling
), sizes AS (
    SELECT load,count(*) AS units FROM demand WHERE load>1 GROUP BY load
), places AS (
    SELECT array_agg(id ORDER BY ceiling,available DESC,path) AS ids,
           array_agg(ceiling ORDER BY ceiling,available DESC,path) AS ceilings,
           array_agg(available ORDER BY ceiling,available DESC,path) AS remaining
    FROM candidates
), plan AS MATERIALIZED (
    SELECT ids,physical_pack_bins(
        ARRAY(SELECT load FROM demand ORDER BY pos),
        ARRAY(SELECT ceiling FROM demand ORDER BY pos),ceilings,remaining,
        array_fill(true,ARRAY[cardinality(ids)])) AS bins
    FROM places WHERE ids IS NOT NULL AND NOT EXISTS (
        SELECT FROM required r WHERE r.minimum>coalesce((
            SELECT sum(c.available) FROM candidates c WHERE c.ceiling>=r.ceiling),0))
    AND NOT EXISTS (
        SELECT FROM sizes s WHERE s.units>coalesce((
            SELECT sum(c.available/s.load) FROM candidates c),0))
)
SELECT d.ord,p.ids[p.bins[d.pos]] AS id FROM plan p CROSS JOIN demand d
WHERE p.bins IS NOT NULL ORDER BY d.ord"""


def relative(c, p, area, carriers, boxes, units):
    source = scope(c, p.source_id)
    levels = source["levels"][source["levels"].index(source["space_type"]) :]
    if source["id"] == area["id"] or levels != area["levels"][area["levels"].index(area["space_type"]) :]:
        conflict("Select compatible source and destination areas")
    positions = {}
    for key in carriers:
        old = set(origins(key, boxes, units, p))
        if len(old) != 1 or None in old:
            conflict("The relative position is missing or ambiguous")
        positions[key] = old.pop()
    rows = c.execute(
        RELATIVE,
        dict(
            origins=sorted(set(positions.values())), source=source["id"], area=area["id"], terminal=levels[-1]
        ),
    ).fetchall()
    by_origin = {row["origin"]: row["id"] for row in rows}
    if by_origin.keys() != set(positions.values()):
        conflict("The relative position is missing or ambiguous")
    return {key: by_origin[value] for key, value in positions.items()}, [source, rows]


def available(c, area, terminal, demand):
    """Limit the time the allocator can hold Site locks. Keep any shorter limit."""
    try:
        with c.transaction():
            previous = c.execute("SHOW statement_timeout").fetchone()["statement_timeout"]
            c.execute(
                """SELECT set_config('statement_timeout',least(nullif(setting::int,0),%s)::text,true)
                         FROM pg_settings WHERE name='statement_timeout'""",
                (SELECTOR_TIMEOUT_MS,),
            )
            rows = c.execute(
                AVAILABLE, dict(area=area, terminal=terminal, demand=Jsonb(demand), count=len(demand))
            ).fetchall()
            c.execute("SELECT set_config('statement_timeout',%s,true)", (previous,))
            return rows
    except QueryCanceled:
        conflict("Area placement took too long")


def plan_area(c, p, area, boxes, units, owner):
    terminal = area["levels"][-1]
    if area["space_type"] == terminal:
        conflict("Select compatible source and destination areas")
    demand = demand_rows(c, p, boxes, units, owner)
    rules = c.execute(
        "SELECT box_usage,box_limit FROM space_sites WHERE id=%s", (area["site_id"],)
    ).fetchone()
    carriers = []
    for row in demand:
        boxed = row["kind"] == "box"
        if (boxed and rules["box_usage"] == "not_used") or (
            not boxed and (terminal == "slot" or rules["box_usage"] == "required")
        ):
            conflict("The Site box setting prevents this placement")
        if boxed and row["members"] > rules["box_limit"]:
            conflict("The box has insufficient capacity")
        if terminal == "slot":
            row["load"] = 1
        carriers.append((row["kind"], row["id"]))
    if p.placement.strategy == "relative":
        return relative(c, p, area, carriers, boxes, units)
    rows = available(c, area["id"], terminal, demand)
    if len(rows) != len(carriers):
        conflict("No complete placement is available")
    return {carriers[row["ord"]]: row["id"] for row in rows}, demand
