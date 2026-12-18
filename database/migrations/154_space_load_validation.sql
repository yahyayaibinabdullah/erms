BEGIN;

CREATE OR REPLACE FUNCTION public.physical_check_space_load(p_space bigint) RETURNS void LANGUAGE plpgsql AS $$
DECLARE dest record;
BEGIN
    IF p_space IS NULL OR p_space<1 THEN RETURN; END IF;
    -- An inherited location starts at a direct placement or reservation.
    IF NOT EXISTS (SELECT FROM public.aggregations WHERE current_space_id=p_space)
       AND NOT EXISTS (SELECT FROM public.aggregations WHERE assigned_space_id=p_space) THEN
        RETURN;
    END IF;
    SELECT s.id,s.space_type,s.security_level_id,c.terminal_limit,c.box_usage,sl.level_number AS ceiling INTO dest
        FROM public.spaces s JOIN public.space_sites c ON c.id=s.site_id
        JOIN public.security_levels sl ON sl.id=s.security_level_id WHERE s.id=p_space;
    IF NOT FOUND THEN RETURN; END IF;
    IF dest.space_type<>'slot' AND dest.terminal_limit IS NOT NULL AND
       (SELECT count(*) FROM public.physical_space_claims(p_space))>dest.terminal_limit THEN
        RAISE EXCEPTION 'The space has insufficient capacity' USING ERRCODE='23514';
    END IF;
    -- Carry the security data with each unit. Only check items in this space.
    IF EXISTS (WITH RECURSIVE units(id,side,medium,security_level_id) AS (
            (SELECT id,1,medium,security_level_id FROM public.aggregations WHERE current_space_id=p_space UNION ALL
             SELECT id,2,medium,security_level_id FROM public.aggregations WHERE assigned_space_id=p_space)
            UNION ALL SELECT a.id,u.side,a.medium,a.security_level_id
              FROM units u JOIN public.aggregations a ON a.parent_aggregation_id=u.id
              WHERE CASE u.side WHEN 1 THEN a.current_space_id IS NULL AND a.current_box_id IS NULL ELSE a.assigned_space_id IS NULL END
        ), levels AS (
            SELECT u.security_level_id FROM units u WHERE u.medium<>'digital'
            AND disposition_private.physical_item_remaining('aggregations',u.id)
            UNION SELECT r.security_level_id FROM units u JOIN public.records r ON r.aggregation_id=u.id
            WHERE r.medium<>'digital' AND disposition_private.physical_item_remaining('records',r.id)
        ) SELECT FROM levels JOIN public.security_levels sl ON sl.id=levels.security_level_id WHERE sl.level_number>dest.ceiling) THEN
        RAISE EXCEPTION 'Stored material exceeds the space security level' USING ERRCODE='23514';
    END IF;
    IF EXISTS (SELECT FROM public.physical_space_claims(p_space) c JOIN public.aggregations a ON a.id=c.aggregation_id
         WHERE ((dest.space_type='slot' OR dest.box_usage='required') AND
          ((c.present AND a.current_space_id IS NOT NULL AND a.current_box_id IS NULL)
            OR (c.home AND a.assigned_space_id IS NOT NULL AND a.assigned_box_id IS NULL)))
         OR (dest.box_usage='not_used' AND ((c.present AND a.current_box_id IS NOT NULL)
          OR (c.home AND a.assigned_box_id IS NOT NULL)))) THEN
        RAISE EXCEPTION 'The Site box setting prevents this placement' USING ERRCODE='23514';
    END IF;
END $$;

INSERT INTO public.schema_migrations(version) VALUES ('154_space_load_validation');
COMMIT;
