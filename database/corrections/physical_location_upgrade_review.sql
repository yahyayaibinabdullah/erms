-- Run after the Site schema is installed and before the location columns change.
-- All three reports use one snapshot. They do not change a location.
BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;

SELECT count(current_location) AS current_values,
       count(assigned_location) AS assigned_values
FROM public.aggregations;

-- Use the generator parser so that escaped braces remain literal text.
SELECT g.id, g.name, g.kind, g.enabled, g.pattern,
       array_agg(DISTINCT p.placeholder ORDER BY p.placeholder) AS location_inputs
FROM public.code_generators g
CROSS JOIN LATERAL public.code_generator_parts(g.pattern) p
WHERE p.placeholder IN ('PRIMARY.CURRENT_LOCATION', 'PRIMARY.ASSIGNED_LOCATION')
GROUP BY g.id
ORDER BY g.id;

WITH explicit_locations AS MATERIALIZED (
    SELECT a.id AS aggregation_id, a.parent_aggregation_id, a.medium,
           a.security_level_id, a.current_location IS DISTINCT FROM a.assigned_location AS locations_differ,
           field.field_name, field.original_value, lower(field.original_value) AS lookup
    FROM public.aggregations a
    CROSS JOIN LATERAL (VALUES ('current_location', a.current_location),
                               ('assigned_location', a.assigned_location)) field(field_name, original_value)
    WHERE field.original_value IS NOT NULL
), lookup_values AS (
    SELECT DISTINCT lookup FROM explicit_locations
), terminals AS MATERIALIZED (
    SELECT s.id, s.code, public.space_full_address(s.id) AS address
    FROM public.spaces s JOIN public.space_hierarchies h ON h.id=s.hierarchy_id
    WHERE s.space_type=h.levels[cardinality(h.levels)] AND EXISTS (SELECT FROM lookup_values)
), candidates AS (
    SELECT v.lookup, t.id, 1 AS priority FROM lookup_values v JOIN terminals t ON lower(t.address)=v.lookup
    UNION ALL
    SELECT v.lookup, t.id, 2 AS priority FROM lookup_values v JOIN terminals t ON lower(t.code)=v.lookup
), best_matches AS (
    SELECT lookup, id, rank() OVER (PARTITION BY lookup ORDER BY priority) AS match_rank FROM candidates
), matches AS (
    SELECT lookup, count(*) AS match_count, min(id) AS first_id FROM best_matches
    WHERE match_rank=1 GROUP BY lookup
)
SELECT e.aggregation_id, e.field_name, e.original_value, e.parent_aggregation_id,
       e.medium, e.security_level_id, e.locations_differ,
       coalesce(m.match_count,0) AS candidate_count,
       candidate.id AS candidate_space_id, site.publication AS candidate_site_status,
       candidate.security_level_id AS candidate_ceiling_id,
       item_level.level_number <= ceiling.level_number AS aggregation_within_candidate_ceiling
FROM explicit_locations e LEFT JOIN matches m USING (lookup)
LEFT JOIN public.spaces candidate ON m.match_count=1 AND candidate.id=m.first_id
LEFT JOIN public.space_sites site ON site.id=candidate.site_id
LEFT JOIN public.security_levels ceiling ON ceiling.id=candidate.security_level_id
JOIN public.security_levels item_level ON item_level.id=e.security_level_id
ORDER BY e.aggregation_id, e.field_name;

COMMIT;
