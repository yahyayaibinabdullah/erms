"""Set-based inherited values needed by search criteria, not page decoration."""
from psycopg import sql

HOLD_FIELDS = {'on_effective_hold', 'resource_state_changes_blocked', 'effective_hold_id'}
SPACE_FIELDS = {"effective_current_location", "effective_assigned_location"}
SPACE_OPERATORS = {"eq", "ne", "in", "not_in", "within", "not_within"}
LOCATION_FIELDS = SPACE_FIELDS | {"assigned_location", "current_location"}

_LOCATION_TREE = sql.SQL("""
    search_locations(id,assigned,current,box) AS (
        SELECT id,assigned_space_id,current_space_id,current_box_id
        FROM aggregations WHERE parent_aggregation_id IS NULL
        UNION ALL
        SELECT child.id,coalesce(child.assigned_space_id,parent.assigned),
               CASE WHEN child.current_box_id IS NULL THEN coalesce(child.current_space_id,parent.current)
                    ELSE child.current_space_id END,
               CASE WHEN child.current_space_id IS NULL THEN coalesce(child.current_box_id,parent.box) END
        FROM aggregations child JOIN search_locations parent ON child.parent_aggregation_id=parent.id
    ), unique_search_locations AS MATERIALIZED (SELECT DISTINCT ON(id) * FROM search_locations)""")

# Build one path per distinct location. The first ID is the exact space.
# A Site check applies to the complete path. Do not expose paths in results.
_VISIBLE_LOCATIONS = sql.SQL("""
    location_sites AS MATERIALIZED (
        SELECT id FROM space_sites WHERE physical_site_readable(id)
    ), used_spaces AS (
        SELECT assigned AS id FROM unique_search_locations WHERE assigned IS NOT NULL
        UNION SELECT current FROM unique_search_locations WHERE current IS NOT NULL
    ), space_paths(id,parent_id,path) AS (
        SELECT s.id,s.parent_id,ARRAY[s.id] FROM used_spaces u JOIN spaces s USING(id)
        WHERE s.id IN (-2,-3) OR s.site_id IN (SELECT id FROM location_sites)
        UNION ALL
        SELECT p.id,s.parent_id,p.path||s.id FROM space_paths p JOIN spaces s ON s.id=p.parent_id
    ), readable_places AS MATERIALIZED (
        SELECT id,path FROM space_paths WHERE parent_id IS NULL
    ), unplaced AS MATERIALIZED (
        SELECT box FROM (SELECT DISTINCT box FROM unique_search_locations
                         WHERE current IS NULL AND box IS NOT NULL) boxes
        WHERE physical_current_address(NULL, box) IS NOT NULL
    ), visible_locations AS MATERIALIZED (
        SELECT l.id, home.path AS assigned, actual.path AS current, u.box IS NOT NULL AS awaiting
        FROM unique_search_locations l
        LEFT JOIN readable_places home ON home.id=l.assigned
        LEFT JOIN readable_places actual ON actual.id=l.current
        LEFT JOIN unplaced u ON u.box=l.box AND l.current IS NULL
    )""")


def uses_space_ids(node):
    if node is None:
        return False
    if node.field in SPACE_FIELDS and node.operator in SPACE_OPERATORS:
        return True
    return uses_space_ids(node.not_) or any(uses_space_ids(child) for child in (node.and_ or node.or_ or []))


def space_match_join(resource, expression, *, projected=False):
    """Use the same visible IDs for direct searches and tab results."""
    if resource not in {"records", "aggregations"} or not uses_space_ids(expression):
        return sql.SQL("")
    source = sql.SQL("visible_locations") if projected else sql.SQL(
        "(WITH RECURSIVE {}, {} SELECT * FROM visible_locations)"
    ).format(_LOCATION_TREE, _VISIBLE_LOCATIONS)
    join = sql.SQL(" LEFT JOIN {} space_match ON ").format(source)
    if resource == "records":
        return join + sql.SQL("space_match.id=resource.aggregation_id")
    return join + sql.SQL("space_match.id=resource.id AND resource.disposition_status<>10")


def requested_fields(request):
    def fields(node):
        if node is None:
            return set()
        return ({node.field} if node.field else set()) | set().union(
            *(fields(child) for child in (node.and_ or node.or_ or []))) | fields(node.not_)
    return fields(request.where) | {s.field for s in request.sort}


def projection_ctes(resource, request):
    """Mirror the search views' values without walking ancestors per candidate.

    Propagate each active hold down the hierarchy once, preserving both direct
    record holds and inherited holds. Locations propagate the nearest non-null
    value, including empty strings, exactly as the canonical SQL functions do.
    These values do not authorize a resource: the caller must still join the
    canonical batch ACL before selecting/ranking any hit. Never return hold IDs
    through the resource response; they are internal filter inputs only.
    """
    fields = requested_fields(request)
    retention = resource == 'aggregations' and any(field.startswith('effective_retention.') for field in fields)
    if not retention and not fields & (HOLD_FIELDS | LOCATION_FIELDS):
        return []
    ctes, columns, joins = [], [], []
    if retention:
        # The canonical resolver depends on the governing root and that root's
        # classification. Resolve each distinct classification once, then join
        # root overrides and propagate their values to descendants.
        ctes.append(sql.SQL('''search_root_map(id,root_id) AS (
            SELECT id,id FROM aggregations WHERE parent_aggregation_id IS NULL
            UNION ALL SELECT child.id,parent.root_id FROM aggregations child
                JOIN search_root_map parent ON child.parent_aggregation_id=parent.id
        ), unique_search_roots AS MATERIALIZED (SELECT DISTINCT ON(id) * FROM search_root_map),
        search_classification_rules AS MATERIALIZED (
            SELECT classes.classification_id,rule.* FROM (
                SELECT DISTINCT classification_id FROM aggregations WHERE parent_aggregation_id IS NULL
            ) classes LEFT JOIN LATERAL effective_classification_retention_rule(classes.classification_id) rule ON true
        ), search_retention_values AS NOT MATERIALIZED (
            SELECT mapping.id,coalesce(local.current_period_years,rule.current_period_years) AS current_period_years,
                   coalesce(local.intermediate_period_years,rule.intermediate_period_years) AS intermediate_period_years,
                   coalesce(local.final_disposition,rule.final_disposition) AS final_disposition
            FROM unique_search_roots mapping JOIN aggregations root ON root.id=mapping.root_id
            LEFT JOIN aggregation_retention_rules local ON local.aggregation_id=root.id
            LEFT JOIN search_classification_rules rule ON rule.classification_id=root.classification_id
        )'''))
    if fields & HOLD_FIELDS:
        ctes.append(sql.SQL('''active_search_holds AS MATERIALIZED (
            SELECT id,preserve_resource_state FROM holds
            WHERE valid_from<=statement_timestamp() AND (valid_to IS NULL OR statement_timestamp()<valid_to)
        ), search_aggregation_holds(aggregation_id,hold_id,preserve_resource_state) AS (
            SELECT assignment.aggregation_id,hold.id,hold.preserve_resource_state
            FROM hold_aggregation_assignments assignment JOIN active_search_holds hold ON hold.id=assignment.hold_id
            UNION
            SELECT child.id,parent.hold_id,parent.preserve_resource_state
            FROM search_aggregation_holds parent JOIN aggregations child ON child.parent_aggregation_id=parent.aggregation_id
        )'''))
        held = sql.SQL('SELECT aggregation_id AS id,hold_id,preserve_resource_state FROM search_aggregation_holds')
        if resource == 'records':
            held = sql.SQL('''SELECT record.id,hold.hold_id,hold.preserve_resource_state
                FROM records record JOIN search_aggregation_holds hold ON hold.aggregation_id=record.aggregation_id
                UNION SELECT assignment.record_id,hold.id,hold.preserve_resource_state
                FROM hold_record_assignments assignment JOIN active_search_holds hold ON hold.id=assignment.hold_id''')
        ctes.append(sql.SQL('''search_hold_values AS MATERIALIZED (
            SELECT id,array_agg(hold_id ORDER BY hold_id) AS hold_ids,bool_or(preserve_resource_state) AS blocked
            FROM ({}) held GROUP BY id
        )''').format(held))
        columns.extend([sql.SQL('hold.id IS NOT NULL AS on_effective_hold'),
                        sql.SQL('coalesce(hold.blocked,false) AS resource_state_changes_blocked'),
                        sql.SQL("coalesce(hold.hold_ids,'{}'::bigint[]) AS effective_hold_ids")])
        joins.append(sql.SQL('LEFT JOIN search_hold_values hold ON hold.id=base.id'))
    if fields & LOCATION_FIELDS:
        ctes.append(_LOCATION_TREE)
        if uses_space_ids(request.where):
            ctes.append(_VISIBLE_LOCATIONS)
        for name, column in [('assigned', 'assigned'), ('current', 'current')]:
            value = sql.SQL('physical_visible_address(location.{})').format(sql.Identifier(column))
            if name == 'current':
                value = sql.SQL('physical_current_address(location.current,location.box)')
            if resource == 'aggregations':
                explicit = sql.SQL('physical_current_address(base.current_space_id,base.current_box_id)') if name == 'current' else sql.SQL('physical_visible_address(base.assigned_space_id)')
                columns.append(sql.SQL('{} AS {}').format(explicit,sql.Identifier(name+'_location')))
                value = sql.SQL('CASE WHEN base.disposition_status<>10 THEN {} END').format(value)
            columns.append(sql.SQL('{} AS {}').format(value, sql.Identifier(f'effective_{name}_location')))
        joins.append(sql.SQL('LEFT JOIN unique_search_locations location ON location.id=base.{}').format(
            sql.Identifier('aggregation_id' if resource == 'records' else 'id')))
    if not columns:
        return ctes
    ctes.append(sql.SQL('search_resources AS NOT MATERIALIZED (SELECT base.*,{} FROM {} base {})').format(
        sql.SQL(',').join(columns), sql.Identifier(resource), sql.SQL(' ').join(joins)))
    return ctes
