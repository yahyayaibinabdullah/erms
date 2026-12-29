-- Use the parent index for inherited locations. Keep both location paths.
BEGIN;
SET LOCAL lock_timeout = '5s';

CREATE OR REPLACE FUNCTION public.physical_space_claims(p_space bigint)
RETURNS TABLE(aggregation_id bigint,present boolean,home boolean) LANGUAGE sql STABLE AS $$
    WITH RECURSIVE paths(id,side) AS (
        (SELECT id,1 FROM public.aggregations WHERE current_space_id=p_space
         UNION ALL SELECT id,2 FROM public.aggregations WHERE assigned_space_id=p_space)
        -- Keep the child lookup on the parent index for each path.
        UNION ALL SELECT a.id,p.side FROM paths p
        CROSS JOIN LATERAL (
            SELECT id,current_space_id,current_box_id,assigned_space_id
            FROM public.aggregations WHERE parent_aggregation_id=p.id OFFSET 0
        ) a
        WHERE CASE p.side WHEN 1 THEN a.current_space_id IS NULL AND a.current_box_id IS NULL ELSE a.assigned_space_id IS NULL END
    ) SELECT a.id,bool_or(p.side=1),bool_or(p.side=2) FROM paths p JOIN public.aggregations a ON a.id=p.id
      WHERE a.medium IN ('mixed','physical') AND (a.current_space_id IS NOT NULL OR a.assigned_space_id IS NOT NULL OR a.current_box_id IS NOT NULL)
        AND a.disposition_status<>10 AND disposition_private.physical_item_remaining('aggregations',a.id)
      GROUP BY a.id
$$;

INSERT INTO public.schema_migrations(version) VALUES ('170_physical_claim_children');
COMMIT;
