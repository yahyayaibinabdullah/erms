"""Resolve the selected carriers and allocate slots inside their mapped branches."""

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from .physical_placement import _LOCATION_CLAIMS, _MOVABLE_SITES

# Each requested path has at most eight levels. Check each Site grant once.
PATHS = f"""WITH RECURSIVE allowed AS MATERIALIZED ({_MOVABLE_SITES}),
    paths(leaf,id,parent_id,depth) AS (
        SELECT s.id,s.id,s.parent_id,0 FROM spaces s JOIN allowed a ON a.id=s.site_id
        WHERE s.id=ANY(%s)
        UNION ALL
        SELECT p.leaf,s.id,s.parent_id,p.depth+1 FROM paths p JOIN spaces s ON s.id=p.parent_id
    ), nodes AS MATERIALIZED (
        SELECT s.id,s.site_id,s.space_type,s.name,s.code,s.storage_order,
            h.levels[cardinality(h.levels)] AS terminal,c.box_limit,c.box_usage
        FROM spaces s JOIN space_hierarchies h ON h.id=s.hierarchy_id
        JOIN space_sites c ON c.id=s.site_id WHERE s.id IN (SELECT id FROM paths)
    )
    SELECT p.leaf,n.* FROM paths p JOIN nodes n USING(id)
    ORDER BY p.leaf,p.depth DESC"""


def paths(c, ids):
    requested = sorted({i for i in ids if i and i > 0})
    if not requested:
        return {}
    result = {}
    for row in c.execute(PATHS, (requested,)).fetchall():
        path = result.setdefault(row.pop("leaf"), [])
        row["address"] = (path[-1]["address"] + "/" if path else "") + row["code"]
        row["is_terminal"] = row["space_type"] == row["terminal"]
        path.append(row)
    if len(result) != len(requested):
        raise HTTPException(404, detail="Space not found")
    return result


def branch_paths(c, group, origins):
    ids = {n for rule in group.branches for n in (rule.source_id, rule.destination_id)}
    ids.update(m.destination_id for m in group.mappings)
    ids.update(v for places in origins.values() for v in places)
    return paths(c, ids)


def matches(places, rules, tree):
    common = set.intersection(*({p["id"] for p in tree.get(place, [])} for place in places))
    return [r.destination_id for r in rules if r.source_id in common]


# A claim can only start at an explicit location. Resolve inherited claims
# once per such location. Never expose another order or a stored item.
BLOCKED = f"""{_LOCATION_CLAIMS},
    blocked AS MATERIALIZED (
        SELECT id,bool_or(occupied) AS occupied FROM (
            SELECT b.current_space_id AS id,true AS occupied FROM physical_boxes b
                JOIN subtree s ON s.id=b.current_space_id
            UNION ALL SELECT b.assigned_space_id,false FROM physical_boxes b
                JOIN subtree s ON s.id=b.assigned_space_id
            UNION ALL SELECT h.destination,false FROM physical_move_holds h
                JOIN subtree s ON s.id=h.destination
            UNION ALL SELECT space_id,present FROM by_space
        ) x GROUP BY id
    )"""


# Start only at the outer roots. A nested branch can share candidate slots.
# Compute claims once per terminal and rank candidates before we return IDs.
SLOTS = f"""WITH RECURSIVE tree(id,space_type,security_level_id,roots,path) AS (
    SELECT id,space_type,security_level_id,ARRAY[id],'{{}}'::bigint[] FROM spaces
    WHERE id=ANY(%(top)s) AND space_active_path(id)
    UNION ALL
    SELECT s.id,s.space_type,s.security_level_id,
        CASE WHEN s.id=ANY(%(roots)s) THEN t.roots||s.id ELSE t.roots END,
        t.path||ARRAY[s.storage_order::bigint,s.id]
    FROM tree t JOIN spaces s ON s.parent_id=t.id
    WHERE t.space_type<>'slot' AND s.id>0 AND NOT s.deactivated
), subtree AS MATERIALIZED (
    SELECT t.id,t.space_type,t.path,l.level_number AS ceiling,t.roots
    FROM tree t JOIN security_levels l ON l.id=t.security_level_id
    WHERE t.space_type='slot'
), {BLOCKED},
needs AS MATERIALIZED (
    SELECT * FROM jsonb_to_recordset(%(needs)s) d(root bigint,minimum int)
), ranked AS (
    SELECT c.id,r.root,c.ceiling,c.path,
        row_number() OVER (PARTITION BY r.root,c.ceiling ORDER BY c.path) AS priority
    FROM subtree c CROSS JOIN LATERAL unnest(c.roots) r(root)
    WHERE NOT EXISTS (SELECT FROM blocked b WHERE b.id=c.id)
), eligible AS (
    SELECT c.id,n.root,n.minimum,c.path,
        row_number() OVER (PARTITION BY n.root,n.minimum ORDER BY c.ceiling,c.path) AS pos
    FROM ranked c JOIN needs n ON n.root=c.root
    WHERE c.priority<=%(count)s AND c.ceiling>=n.minimum
)
SELECT root,minimum,id FROM eligible WHERE pos<=%(count)s ORDER BY root,minimum,pos"""


def assign_slots(needs, candidates):
    """Try free slots first. Reroute a tentative choice if two branches overlap."""
    occupied = {}
    result = {}

    def fit(key, seen):
        choices = candidates.get(needs[key], ())
        for slot in choices:
            if slot not in occupied:
                break
        else:
            for slot in choices:
                if slot not in seen:
                    seen.add(slot)
                    if fit(occupied[slot], seen):
                        break
            else:
                return False
        occupied[slot] = key
        result[key] = slot
        return True

    for key in sorted(needs, key=lambda k: (len(candidates.get(needs[k], ())), -needs[k][1], k)):
        if not fit(key, set()):
            return None
    return result


def allocate(c, group):
    from .physical_bulk import conflict, inventory, origins, owners
    from .physical_runs import demand_rows

    keys, boxes, units = inventory(c, group)
    if c.execute(
        """SELECT 1 FROM physical_move_holds WHERE
        (kind='box' AND item_id=ANY(%s)) OR (kind='aggregation' AND item_id=ANY(%s)) LIMIT 1""",
        (sorted(boxes), sorted(units)),
    ).fetchone():
        conflict("An active move order protects this item or destination")
    demand = demand_rows(c, group, boxes, units, owners(group, keys, boxes, units))
    rows = {(r["kind"], r["id"]): r for r in demand}
    sources = {k: origins(k, boxes, units, group) for k in rows}
    tree = branch_paths(c, group, sources)
    explicit = {(m.kind, m.id): m.destination_id for m in group.mappings}
    taken = set(explicit.values())
    if len(taken) != len(group.mappings) or explicit.keys() - rows.keys() or not rows:
        conflict("Review the selected items and their mappings")
    needs = {}
    for key, item in rows.items():
        rules = matches(sources[key], group.branches, tree)
        if len(rules) != 1:
            conflict("Map each selected item to one terminal space")
        root = rules[0]
        node = tree[root][-1]
        if key[0] != "box" or node["terminal"] != "slot" or node["box_usage"] == "not_used":
            conflict("The Site box setting prevents this placement")
        if item["members"] > node["box_limit"]:
            conflict("The box has insufficient capacity")
        if key in explicit:
            slot = tree[explicit[key]]
            if slot[-1]["space_type"] != "slot" or root not in {v["id"] for v in slot}:
                conflict("The terminal space is outside the mapped destination branch")
            root = explicit[key]
        needs[key] = root, item["ceiling"]
    if needs:
        roots = {root for root, _ in needs.values()}
        top = sorted(r for r in roots if not any(n["id"] in roots for n in tree[r][:-1]))
        pairs = [dict(root=r, minimum=m) for r, m in sorted(set(needs.values()))]
        choices = {}
        for slot in c.execute(
            SLOTS, dict(top=top, roots=sorted(roots), needs=Jsonb(pairs), count=len(needs))
        ).fetchall():
            choices.setdefault((slot["root"], slot["minimum"]), []).append(slot["id"])
        assigned = assign_slots(needs, choices)
        if not assigned:
            conflict("No complete placement is available")
        tree.update(paths(c, assigned.values()))
        explicit.update(assigned)
    return {
        "mappings": [
            dict(
                kind=k[0],
                id=k[1],
                code=rows[k]["code"],
                destination_id=slot,
                address=tree[slot][-1]["address"],
            )
            for k, slot in sorted(explicit.items())
        ]
    }
