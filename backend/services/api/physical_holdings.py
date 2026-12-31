"""Read authorized holdings, their locations and boxes awaiting placement."""

from .dashboard_visibility import visibility_ctes
from .entity_localization import localized_projection
from .physical_spaces import BOX_FULL, BOX_LIMIT, READABLE_BOX_SCOPE, READABLE_STORAGE


# Use the directory rules for a box and for a link to a containing box.
_BOXES = f"""WITH visible_locations AS MATERIALIZED (
    {READABLE_STORAGE}
    SELECT b.id,b.code,b.current_space_id,b.assigned_space_id
    FROM physical_boxes b {READABLE_BOX_SCOPE}
    AND (b.current_space_id IN (SELECT id FROM subtree)
         OR b.assigned_space_id IN (SELECT id FROM subtree))
) SELECT id,code,current_space_id IN (SELECT id FROM subtree) AS present,
    assigned_space_id IN (SELECT id FROM subtree) AS home
    FROM visible_locations"""


def _locations(connection, rows, language):
    """Resolve both sides for the returned page in one database request."""
    if not rows:
        return
    keys = {kind: [r["id"] for r in rows if r["kind"] == kind] for kind in ("box", "aggregation")}
    data = connection.execute(READABLE_STORAGE + """,
        units AS (
            SELECT 'box' AS kind,id,CASE WHEN EXISTS (SELECT FROM physical_move_holds h WHERE h.kind='box' AND h.item_id=physical_boxes.id AND h.transit) THEN -4 ELSE current_space_id END AS current_id,assigned_space_id AS assigned_id,
                   NULL::bigint AS current_box_id,NULL::bigint AS assigned_box_id
            FROM physical_boxes WHERE id=ANY(%(box)s)
            UNION ALL
            SELECT 'aggregation',a.id,l.current_id,l.assigned_id,a.current_box_id,a.assigned_box_id
            FROM aggregations a CROSS JOIN LATERAL physical_location_ids(a.id) l
            WHERE a.id=ANY(%(aggregation)s)
        ), sides AS MATERIALIZED (
            SELECT u.kind,u.id,v.* FROM units u CROSS JOIN LATERAL
            (VALUES ('current',current_id,current_box_id),('assigned',assigned_id,assigned_box_id))
                AS v(side,place,container)
        ), containers AS (
            SELECT b.id,b.code,b.external_reference FROM physical_boxes b """ + READABLE_BOX_SCOPE + """
            AND b.id IN (SELECT container FROM sides)
        )
        SELECT x.kind,x.id,x.side,b.id AS box_id,b.code AS box_code,b.external_reference AS reference,
               (x.place>0 AND s.id IS NULL) OR (x.container IS NOT NULL AND b.id IS NULL) AS restricted,
               physical_location_address(coalesce(s.id,CASE WHEN x.place<0 THEN x.place END)) AS address,
               s.name,s.translations,s.site_id,p.name AS parent_name,p.translations AS parent_translations,
               site.name AS site_name,site.translations AS site_translations
        FROM sides x LEFT JOIN spaces s ON s.id=x.place AND s.site_id IN (SELECT site_id FROM readable)
        LEFT JOIN spaces p ON p.id=s.parent_id AND p.id<>s.site_id
        LEFT JOIN spaces site ON site.id=s.site_id
        LEFT JOIN containers b ON b.id=x.container""", keys).fetchall()
    index = {(r["kind"], r["id"]): r for r in rows}
    for item in data:
        row = index[item["kind"], item["id"]]
        side = item["side"]
        if item["restricted"]:
            row[side] = {"restricted": True}
            continue
        location = {k: item[k] for k in ("address", "site_id", "box_id", "box_code", "reference")}
        for prefix in ("", "parent_", "site_"):
            source = {k: item[prefix + k] for k in ("name", "translations")}
            location[prefix + "name"] = localized_projection(source, language, "name")["name"]
        row[side] = location


def holdings_page(connection, candidates, header, language, view, sort, descending, offset, limit):
    # The selected order must apply before LIMIT. Resolve other addresses only for the page.
    boxes = view == "boxes"
    order = "v.code"
    join = ""
    if sort != "code" and view != "counts":
        side = {"current": "current", "assigned": "assigned"}[sort]
        if boxes:
            join = "JOIN physical_boxes b USING(id)"
            order = f"space_full_address(b.{side}_space_id)"
        else:
            join = "CROSS JOIN LATERAL physical_location_ids(v.id) loc"
            order = f"""CASE WHEN loc.{side}_id IN (SELECT id FROM spaces
                WHERE site_id IN ({READABLE_STORAGE} SELECT site_id FROM readable))
                THEN space_full_address(loc.{side}_id) END"""
    direction = "DESC" if descending else "ASC"
    source = "visible_boxes" if boxes else "visible_items"
    fields = f"b.external_reference,{BOX_FULL} AS full" if boxes else "a.title"
    table = "physical_boxes b" if boxes else "aggregations a"
    result = connection.execute(candidates + f""",
        visible_boxes AS MATERIALIZED ({_BOXES}),
        visible_items AS MATERIALIZED (
            SELECT a.id,a.aggregation_number AS code,c.present,c.home FROM claims c
            JOIN authorized_aggregations access USING(id) JOIN aggregations a USING(id)
        ), selected AS (
            SELECT v.*,{order} AS rank FROM {source} v {join}
            ORDER BY rank {direction} NULLS LAST,v.id {direction} LIMIT %(limit)s OFFSET %(offset)s
        )
        SELECT (SELECT count(*) FROM visible_boxes) AS boxes,
               (SELECT count(*) FROM visible_items) AS aggregations, p.id,p.code,p.present,p.home,{fields}
        FROM (SELECT 1) anchor LEFT JOIN selected p ON true LEFT JOIN {table} USING(id)
        ORDER BY p.rank {direction} NULLS LAST,p.id {direction}""",
        dict(space=header["id"], limit=0 if view == "counts" else limit, offset=offset)).fetchall()
    totals = {key: result[0][key] for key in ("boxes", "aggregations")}
    rows = []
    for row in result:
        if row["id"] is not None:
            row.pop("boxes")
            row.pop("aggregations")
            row["kind"] = "box" if boxes else "aggregation"
            rows.append(row)
    _locations(connection, rows, language)
    return dict(space=header, items=rows, totals=totals, has_more=offset + limit < totals.get(view, 0))


def directory_page(connection, language, query, sort, descending, offset, limit):
    """Select the authorized page. Only a capacity sort needs all membership decisions."""
    capacity = sort == "capacity"
    direction = "DESC" if descending else "ASC"
    rank = {"code": "b.code", "assigned": "space_full_address(b.assigned_space_id)",
            "current": "space_full_address(b.current_space_id)", "capacity": "NULL::text"}[sort]
    order = f"rank {direction} NULLS LAST,id {direction}"
    bound = f"ORDER BY {order} LIMIT %(limit)s OFFSET %(offset)s"
    # A restricted box has no numeric rank. A full box always sorts as full.
    capacity_rank = """CASE WHEN status.full THEN 1 WHEN restricted THEN -2 WHEN box_limit IS NULL THEN -1
                            ELSE (occupied+reserved)::numeric/box_limit END"""
    rows = connection.execute(f"""
        WITH RECURSIVE visible AS MATERIALIZED (
            {READABLE_STORAGE}
            SELECT b.id,b.code,b.current_space_id,b.assigned_space_id,b.site_id,{rank} AS rank
            FROM physical_boxes b {READABLE_BOX_SCOPE} AND starts_with(b.code, upper(%(q)s))
        ), selected AS MATERIALIZED (
            SELECT * FROM visible {'' if capacity else bound}
        ), members AS MATERIALIZED (
            SELECT id,current_box_id AS box_id,true AS present FROM aggregations
            WHERE current_box_id IN (SELECT id FROM selected)
            UNION ALL
            SELECT id,assigned_box_id,false FROM aggregations
            WHERE assigned_box_id IN (SELECT id FROM selected)
              AND assigned_box_id IS DISTINCT FROM current_box_id
        ), candidate_ids AS MATERIALIZED (SELECT DISTINCT id FROM members),
        {visibility_ctes(candidate_resource="aggregations", ordinary_access=True)},
        counts AS (
            SELECT box_id,count(*) FILTER (WHERE present) AS occupied,
                   count(*) FILTER (WHERE NOT present) AS reserved,
                   bool_or(v.id IS NULL) AS restricted,bool_or(v.id IS NOT NULL) AS has_visible
            FROM members LEFT JOIN authorized_aggregations v USING(id) GROUP BY box_id
        ), measured AS MATERIALIZED (
            SELECT b.id,b.code,b.current_space_id,b.assigned_space_id,b.rank AS initial_rank,
                   {BOX_LIMIT} AS box_limit,coalesce(occupied,0) AS occupied,coalesce(reserved,0) AS reserved,
                   coalesce(restricted,false) AS restricted,coalesce(has_visible,false) AS has_visible
            FROM selected b LEFT JOIN counts c ON c.box_id=b.id
        ), status AS (
            SELECT *,occupied+reserved>=box_limit AS full FROM measured
        ), result AS (
            SELECT *,{capacity_rank if capacity else 'initial_rank'} AS rank
            FROM status {bound if capacity else ''}
        )
        SELECT totals.total,r.id,r.code,b.external_reference,r.full,r.restricted,r.has_visible,
               CASE WHEN NOT r.restricted THEN r.box_limit END AS box_limit,
               CASE WHEN NOT r.restricted THEN r.occupied END AS occupied,
               CASE WHEN NOT r.restricted THEN r.reserved END AS reserved,
               space_full_address(r.assigned_space_id) AS assigned_address,
               CASE WHEN EXISTS(SELECT FROM physical_move_holds h WHERE h.kind='box' AND h.item_id=r.id AND h.transit)
               THEN 'In storage transit' ELSE space_full_address(r.current_space_id) END AS current_address,
               a.name AS assigned_name,a.translations AS assigned_translations,
               c.name AS current_name,c.translations AS current_translations
        FROM (SELECT count(*) AS total FROM visible) totals LEFT JOIN result r ON true
        LEFT JOIN physical_boxes b ON b.id=r.id LEFT JOIN spaces a ON a.id=r.assigned_space_id
        LEFT JOIN spaces c ON c.id=r.current_space_id
        ORDER BY r.rank {direction} NULLS LAST,r.id {direction}""",
        dict(q=query, limit=limit, offset=offset)).fetchall()
    total = rows[0]["total"]
    items = [row for row in rows if row["id"] is not None]
    for row in items:
        row.pop("total")
        for side in ("assigned", "current"):
            place = {"name": row[side + "_name"], "translations": row.pop(side + "_translations")}
            row[side + "_name"] = localized_projection(place, language, "name")["name"]
    return dict(items=items, total=total, has_more=offset + len(items) < total)


def waiting_page(connection, site_id, sort, descending, offset, limit, *, count_only):
    from .physical_spaces import _VISIBLE
    from fastapi import HTTPException

    allowed = f"""WITH RECURSIVE allowed AS MATERIALIZED (
        SELECT id FROM space_sites site WHERE site.id=%(site)s AND {_VISIBLE}
    ), waiting AS MATERIALIZED (
        SELECT b.id,b.code,b.date_created FROM physical_boxes b JOIN allowed ON b.site_id=allowed.id
        WHERE b.current_space_id IS NULL AND b.assigned_space_id IS NULL AND b.replaced_by_id IS NULL
          AND NOT EXISTS(SELECT FROM physical_move_holds h WHERE h.kind='box' AND h.item_id=b.id)
    )"""
    args = dict(site=site_id, limit=limit, offset=offset)
    if count_only:
        rows = connection.execute(allowed + """
            SELECT (SELECT count(*) FROM waiting) AS total,NULL AS id FROM allowed""", args).fetchall()
    else:
        order = {"code": "code", "registered": "date_created", "contents": "member_count"}[sort]
        direction = "DESC" if descending else "ASC"
        order_by = f"{order} {direction},id {direction}"
        # Only a sort on the number of visible members needs counts for all boxes.
        bound = "LIMIT %(limit)s OFFSET %(offset)s"
        candidates = ("SELECT * FROM waiting" if sort == "contents" else
                      f"SELECT * FROM waiting ORDER BY {order_by} {bound}")
        page = f"ORDER BY {order_by} {bound}" if sort == "contents" else ""
        rows = connection.execute(allowed + f""",
            selected AS MATERIALIZED ({candidates}),
            members AS MATERIALIZED (
                SELECT id,current_box_id AS box_id FROM aggregations WHERE current_box_id IN (SELECT id FROM selected)
                UNION SELECT id,assigned_box_id FROM aggregations WHERE assigned_box_id IN (SELECT id FROM selected)
            ), candidate_ids AS MATERIALIZED (SELECT DISTINCT id FROM members),
            {visibility_ctes(candidate_resource="aggregations", ordinary_access=True)},
            counted AS (
                SELECT s.*,coalesce(m.n,0) AS member_count,coalesce(m.restricted,false) AS restricted
                FROM selected s LEFT JOIN (
                    SELECT box_id,count(v.id) AS n,bool_or(v.id IS NULL) AS restricted
                    FROM members LEFT JOIN authorized_aggregations v USING(id) GROUP BY box_id
                ) m ON m.box_id=s.id
            ), result AS (SELECT * FROM counted {page})
            SELECT (SELECT count(*) FROM waiting) AS total,r.*,b.external_reference,{BOX_FULL} AS full
            FROM allowed LEFT JOIN result r ON true LEFT JOIN physical_boxes b ON b.id=r.id
            ORDER BY r.{order} {direction},r.id {direction}""", args).fetchall()
    if not rows:
        raise HTTPException(404, detail="Site not found")
    total = rows[0]["total"]
    items = [r for r in rows if r["id"] is not None]
    for row in items:
        row.pop("total")
        row["kind"] = "box"
    return dict(total=total, items=items, has_more=not count_only and offset+limit < total)

