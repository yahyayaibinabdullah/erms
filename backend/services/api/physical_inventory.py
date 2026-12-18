"""Capture inventory expectations and show only evidence the caller can read."""
from .dashboard_visibility import visibility_ctes

ACCESS = visibility_ctes(candidate_resource="aggregations", ordinary_access=True, restrict_grant_sources=True)

# Limit the box lookup before any access check. Each statement checks both
# locations against the current Site permissions, including the right to move.
BOX_ACCESS = """
    scoped_boxes AS MATERIALIZED (
        SELECT b.id,b.version,b.code,b.current_space_id,b.assigned_space_id,b.site_id,
               b.registering_role_id,b.replaced_by_id,c.site_id AS current_site,h.site_id AS home_site
        FROM candidate_boxes b
        LEFT JOIN spaces c ON c.id=b.current_space_id LEFT JOIN spaces h ON h.id=b.assigned_space_id
    ), box_sites AS MATERIALIZED (
        SELECT current_site AS id FROM scoped_boxes
        UNION SELECT home_site FROM scoped_boxes
        UNION SELECT site_id FROM scoped_boxes WHERE current_space_id IS NULL AND assigned_space_id IS NULL
    ), readable_sites AS MATERIALIZED (
        SELECT id FROM box_sites WHERE id IS NOT NULL AND physical_site_readable(id)
    ), checked_boxes AS MATERIALIZED (
        SELECT b.id,b.version,b.code,b.current_space_id,b.replaced_by_id,
            ((b.current_space_id IS NULL OR b.current_space_id IN (-2,-3) OR b.current_site IN (SELECT id FROM readable_sites))
            AND (b.assigned_space_id IS NULL OR b.assigned_space_id IN (-2,-3) OR b.home_site IN (SELECT id FROM readable_sites))
            AND (b.current_space_id IS NOT NULL OR b.assigned_space_id IS NOT NULL
                 OR b.site_id IN (SELECT id FROM readable_sites)
                 OR (b.site_id IS NULL AND b.registering_role_id IN (
                     SELECT physical_box_roles('spaces.administer') UNION SELECT physical_box_roles('spaces.view')
                     UNION SELECT physical_box_roles('aggregation.location.change'))))) IS TRUE AS readable
        FROM scoped_boxes b
    )"""

SESSION_BOXES = """SELECT entity_id AS id FROM physical_scan_items WHERE session_id=%(id)s AND kind='box'"""

MANIFEST = """WITH RECURSIVE tree(id) AS (
    SELECT %(space_id)s::bigint UNION ALL SELECT s.id FROM spaces s JOIN tree ON tree.id=s.parent_id WHERE %(subtree)s),
    occupied_places AS MATERIALIZED (
        SELECT DISTINCT a.current_space_id AS id FROM aggregations a JOIN tree t ON t.id=a.current_space_id),
    claims AS MATERIALIZED (SELECT t.id AS place,c.aggregation_id AS id FROM occupied_places t
        CROSS JOIN LATERAL physical_space_claims(t.id) c WHERE c.present),
    candidate_ids AS MATERIALIZED (SELECT id FROM claims), """+ACCESS+""",
    candidate_boxes AS MATERIALIZED (
        SELECT b.* FROM physical_boxes b JOIN tree ON tree.id=b.current_space_id
        WHERE b.replaced_by_id IS NULL), """+BOX_ACCESS+""",
    contents AS MATERIALIZED (
    SELECT 'aggregation' AS kind,a.id,a.version,c.place,(v.id IS NOT NULL) AS readable
        FROM claims c JOIN aggregations a USING(id) LEFT JOIN authorized_aggregations v USING(id)
    UNION ALL SELECT 'box',id,version,current_space_id,readable FROM checked_boxes)"""


def manifest(c, s, freeze=False):
    save = """, saved AS (INSERT INTO physical_scan_items(session_id,kind,entity_id,expected,expected_space_id,expected_address,outcome)
        SELECT %(id)s,kind,id,true,place,space_full_address(place),'unscanned' FROM contents WHERE readable RETURNING 1)""" if freeze else ""
    return c.execute(MANIFEST+save+""" SELECT coalesce(bool_or(NOT readable),false) AS limited,
        md5(coalesce(string_agg(concat_ws('/',kind,id,place,version),',' ORDER BY kind,id)
            FILTER(WHERE readable),'')) AS token FROM contents""",s).fetchone()


ROWS = """WITH RECURSIVE candidate_ids AS MATERIALIZED (SELECT entity_id AS id FROM physical_scan_items
    WHERE session_id=%(id)s AND kind='aggregation'), """+ACCESS+""",
    scan_aggregations AS MATERIALIZED (
    SELECT i.*,a.aggregation_number AS code,NULL::bigint AS place,
        a.current_box_id,a.assigned_box_id FROM physical_scan_items i JOIN authorized_aggregations v ON v.id=i.entity_id
        JOIN aggregations a ON a.id=v.id
        WHERE i.session_id=%(id)s AND i.kind='aggregation' AND a.medium IN ('mixed','physical')
        AND a.disposition_status<>10 AND disposition_private.physical_item_remaining('aggregations',a.id)),
    box_ids AS MATERIALIZED ("""+SESSION_BOXES+"""
        UNION SELECT current_box_id FROM scan_aggregations WHERE current_box_id IS NOT NULL
        UNION SELECT group_box_id FROM physical_scan_items WHERE session_id=%(id)s AND group_box_id IS NOT NULL),
    candidate_boxes AS MATERIALIZED (
        SELECT b.* FROM physical_boxes b WHERE b.id=ANY(ARRAY(SELECT id FROM box_ids))
    ), """+BOX_ACCESS+""",
    readable_items AS (
    SELECT * FROM scan_aggregations
    UNION ALL SELECT i.*,b.code,b.current_space_id,NULL,NULL
        FROM physical_scan_items i JOIN checked_boxes b ON b.id=i.entity_id WHERE i.session_id=%(id)s
        AND i.kind='box' AND b.readable AND (b.replaced_by_id IS NULL OR %(done)s)
    UNION ALL SELECT i.*,s.code,s.id,NULL,NULL FROM physical_scan_items i JOIN spaces s
        ON s.id=i.entity_id WHERE i.session_id=%(id)s AND i.kind='space' AND physical_site_readable(s.site_id)
    UNION ALL SELECT i.*,e.after_state->>'code',NULL::bigint,NULL,NULL
      FROM physical_scan_items i JOIN event_history e ON e.entity_type='physical_box' AND e.entity_id=i.entity_id
        AND e.operation='INVENTORY_OBSERVATION' AND e.correlation_id=i.session_id
      WHERE %(done)s AND i.session_id=%(id)s AND i.kind='box'
        AND NOT EXISTS(SELECT FROM physical_boxes b WHERE b.id=i.entity_id)),
    visible AS (SELECT r.* FROM readable_items r WHERE NOT %(done)s OR %(action)s<>'inventory' OR NOT EXISTS(
        SELECT FROM event_history e WHERE e.entity_type=CASE r.kind WHEN 'box' THEN 'physical_box' ELSE r.kind END
          AND e.entity_id=r.entity_id AND e.operation='INVENTORY_OBSERVATION' AND e.correlation_id=r.session_id
          AND NOT physical_event_sites_visible(NULL,e.after_state)))"""


def page(c,s,offset,limit):
    args=dict(id=s["id"],done=s["step"]=="done",offset=offset,limit=limit+1,mode=s["mode"],action=s["action"])
    row=c.execute(ROWS+""", totals AS (
        SELECT count(*) FILTER (WHERE outcome='found') AS found,
        count(*) FILTER (WHERE outcome='unscanned') AS unscanned,
        count(*) FILTER (WHERE outcome='elsewhere') AS elsewhere,
        count(*) FILTER(WHERE observed_at IS NOT NULL AND NOT
        (%(action)s='move' AND kind='aggregation' AND EXISTS(SELECT FROM visible b WHERE b.kind='box' AND
          (b.entity_id=v.group_box_id OR (%(mode)s IN ('move','relocate') AND b.entity_id=v.current_box_id)
            OR (%(mode)s IN ('home','relocate') AND b.entity_id=v.assigned_box_id))))) AS count,
        EXISTS(SELECT FROM physical_scan_items i WHERE i.session_id=%(id)s AND NOT EXISTS
            (SELECT FROM visible x WHERE (x.kind,x.entity_id)=(i.kind,i.entity_id))) AS hidden FROM visible v),
        paged AS MATERIALIZED (SELECT * FROM visible ORDER BY observed_at DESC NULLS LAST,kind,entity_id
            LIMIT %(limit)s OFFSET %(offset)s),
        details AS (SELECT kind,entity_id AS id,code,expected,observed_at,recorded_at,outcome,
            (SELECT b.code FROM checked_boxes b WHERE b.id=paged.current_box_id AND b.readable) AS box_code,
            (SELECT b.id FROM checked_boxes b WHERE b.id=paged.group_box_id AND b.readable) AS group_box_id,
            physical_visible_address(CASE WHEN kind='aggregation' THEN (SELECT current_id FROM physical_location_ids(entity_id))
                ELSE place END) AS address,physical_visible_address(destination_id) AS destination,
            CASE WHEN %(action)s='inventory' OR physical_readable_space(expected_space_id) IS NOT NULL THEN expected_address END AS expected_address,
            CASE WHEN %(action)s='inventory' OR physical_readable_space(observed_space_id) IS NOT NULL THEN observed_address END AS observed_address
            FROM paged)
        SELECT totals.*,coalesce((SELECT jsonb_agg(to_jsonb(d) ORDER BY observed_at DESC NULLS LAST,kind,id)
            FROM details d),'[]') AS items FROM totals""",args).fetchone()
    rows=row.pop("items")
    return dict(items=rows[:limit],has_more=len(rows)>limit,**row)


def save_evidence(c,s):
    # Keep item details in that item's own history. The space event contains no item identities.
    c.execute(ROWS+""" INSERT INTO event_history(entity_type,entity_id,operation,actor_type,actor_user_id,source,
        correlation_id,after_state,metadata)
        SELECT CASE WHEN kind='box' THEN 'physical_box' ELSE kind END,entity_id,'INVENTORY_OBSERVATION',
        'user',current_user_id(),coalesce(nullif(current_setting('app.event_source',true),''),'api'),%(id)s,
        jsonb_strip_nulls(jsonb_build_object('site_id',%(site_id)s::bigint,
          'current_site_id',coalesce((SELECT site_id FROM spaces WHERE id=l.current_id),
              (SELECT site_id FROM spaces WHERE id=b.current_space_id),
              CASE WHEN b.current_space_id IS NULL AND b.assigned_space_id IS NULL THEN b.site_id END),
          'assigned_site_id',coalesce((SELECT site_id FROM spaces WHERE id=l.assigned_id),
              (SELECT site_id FROM spaces WHERE id=b.assigned_space_id)),
          'code',visible.code)),
        jsonb_strip_nulls(jsonb_build_object('outcome',outcome,'observed_at',observed_at,'recorded_at',recorded_at,'expected_address',expected_address,
            'observed_address',observed_address))
        FROM visible LEFT JOIN physical_boxes b ON visible.kind='box' AND b.id=visible.entity_id
        LEFT JOIN LATERAL physical_location_ids(CASE WHEN visible.kind='aggregation' THEN visible.entity_id END) l ON true""",dict(s,done=False))
    c.execute("""INSERT INTO event_history(entity_type,entity_id,operation,actor_type,actor_user_id,source,correlation_id,after_state,metadata)
        SELECT 'space',%(space_id)s,'INVENTORY_COMPLETED','user',current_user_id(),coalesce(nullif(current_setting('app.event_source',true),''),'api'),
        %(id)s,jsonb_build_object('site_id',%(site_id)s::bigint,'full_address',space_full_address(%(space_id)s)),
        jsonb_build_object('limited',%(limited)s::boolean,'incomplete',%(incomplete)s::boolean,
        'manifest_changed',%(manifest_changed)s::boolean)""",s)
