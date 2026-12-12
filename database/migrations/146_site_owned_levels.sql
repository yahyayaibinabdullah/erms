BEGIN;

LOCK TABLE public.spaces, public.space_hierarchies IN ACCESS EXCLUSIVE MODE;
-- Stop before changing any data if two former hierarchies contain the same Site code.
DO $$
DECLARE duplicates text;
BEGIN
    SELECT string_agg(code, ', ' ORDER BY code) INTO duplicates FROM (
        SELECT lower(code) AS code FROM public.spaces WHERE space_type='site'
        GROUP BY lower(code) HAVING count(*)>1
    ) d;
    IF duplicates IS NOT NULL THEN
        RAISE EXCEPTION 'Give each Site a unique code before upgrading. Duplicate Site codes: %', duplicates;
    END IF;
END $$;

SELECT set_config('app.event_source','migration',true);
-- Apply the former hierarchy status to its Sites before removing the separate status.
UPDATE public.spaces s SET deactivated=true,deactivation_reason=h.deactivation_reason
FROM public.space_hierarchies h WHERE s.space_type='site' AND h.id=s.hierarchy_id
    AND h.deactivated AND NOT s.deactivated;
SET CONSTRAINTS ALL IMMEDIATE;
ALTER TABLE public.spaces DISABLE TRIGGER validate_space;
DROP TRIGGER validate_space_hierarchies_translations ON public.space_hierarchies;
DROP INDEX public.space_hierarchy_code;

-- Keep one existing definition. Copy its levels for each of the other Sites.
DO $$
DECLARE r record; owned bigint;
BEGIN
    FOR r IN SELECT s.id,s.hierarchy_id,
        row_number() OVER (PARTITION BY s.hierarchy_id ORDER BY s.id) AS position
        FROM public.spaces s JOIN public.space_hierarchies h ON h.id=s.hierarchy_id
        WHERE s.space_type='site'
    LOOP
        IF r.position>1 THEN
            INSERT INTO public.space_hierarchies(code,name,levels,version)
                SELECT h.code,h.name,h.levels,h.version FROM public.space_hierarchies h WHERE h.id=r.hierarchy_id
                RETURNING id INTO owned;
            UPDATE public.spaces SET hierarchy_id=owned WHERE site_id=r.id;
        END IF;
    END LOOP;
END $$;
ALTER TABLE public.spaces ENABLE TRIGGER validate_space;
DROP INDEX public.space_root_code;
CREATE UNIQUE INDEX space_root_code ON public.spaces(lower(code)) WHERE space_type='site';
CREATE UNIQUE INDEX space_one_site_per_hierarchy ON public.spaces(hierarchy_id) WHERE space_type='site';
CREATE OR REPLACE FUNCTION public.space_full_address(p_space bigint) RETURNS text LANGUAGE sql STABLE AS $$
    WITH RECURSIVE path AS (
        SELECT id,parent_id,code AS address FROM public.spaces WHERE id=p_space AND id>0
        UNION ALL
        SELECT parent.id,parent.parent_id,parent.code || '/' || path.address
        FROM path JOIN public.spaces parent ON parent.id=path.parent_id
    )
    SELECT path.address FROM path
    WHERE path.parent_id IS NULL
$$;

CREATE OR REPLACE FUNCTION public.space_history_snapshot(kind text, snapshot jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE STRICT AS $$
DECLARE
    address text;
BEGIN
    IF kind='physical_box' THEN
        RETURN snapshot || jsonb_strip_nulls(jsonb_build_object('site_address',public.space_full_address((snapshot->>'site_id')::bigint),
            'current_address',public.space_full_address((snapshot->>'current_space_id')::bigint),
            'assigned_address',public.space_full_address((snapshot->>'assigned_space_id')::bigint),
            'current_site_id',(SELECT site_id FROM public.spaces WHERE id=(snapshot->>'current_space_id')::bigint),
            'assigned_site_id',(SELECT site_id FROM public.spaces WHERE id=(snapshot->>'assigned_space_id')::bigint)));
    ELSIF kind='space' AND (snapshot->>'id')::bigint>0 THEN
        address:=concat_ws('/',public.space_full_address((snapshot->>'parent_id')::bigint),snapshot->>'code');
    ELSIF kind IN ('space_site','space_site_grant') THEN
        address:=public.space_full_address(
            (CASE WHEN kind='space_site' THEN snapshot->>'id' ELSE snapshot->>'site_id' END)::bigint);
    END IF;
    RETURN snapshot || jsonb_strip_nulls(jsonb_build_object('full_address',address));
END $$;

CREATE OR REPLACE FUNCTION public.validate_space_site() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    template text[];
BEGIN
    IF TG_OP='UPDATE' AND NEW.id<>OLD.id THEN
        RAISE EXCEPTION 'Site settings cannot change owner' USING ERRCODE='23514';
    END IF;
    SELECT h.levels INTO template FROM public.spaces s JOIN public.space_hierarchies h ON h.id=s.hierarchy_id
        WHERE s.id=NEW.id AND s.space_type='site' FOR SHARE OF h;
    IF NOT FOUND OR (NEW.box_usage='not_used' AND 'slot'=ANY(template)) THEN
        RAISE EXCEPTION 'Invalid Site or incompatible box usage' USING ERRCODE='23514';
    END IF;
    IF TG_OP='INSERT' AND NEW.publication<>'draft' THEN
        RAISE EXCEPTION 'A new Site must start as Draft' USING ERRCODE='23514';
    END IF;
    IF TG_OP='UPDATE' AND OLD.publication='draft' AND NEW.publication='published' THEN
        PERFORM id FROM public.spaces WHERE id=NEW.id FOR UPDATE;
        IF NOT EXISTS (
            WITH RECURSIVE usable AS (
                SELECT s.id,s.space_type FROM public.spaces s
                WHERE s.id=NEW.id AND NOT s.deactivated
                UNION ALL
                SELECT child.id,child.space_type FROM public.spaces child
                JOIN usable parent ON child.parent_id=parent.id WHERE NOT child.deactivated
            )
            SELECT FROM usable WHERE space_type=template[cardinality(template)]
        ) THEN
            RAISE EXCEPTION 'Publication requires an active terminal space' USING ERRCODE='23514';
        END IF;
    END IF;
    RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION public.space_active_path(p_space bigint) RETURNS boolean LANGUAGE sql STABLE AS $$
    WITH RECURSIVE path AS (
        SELECT id,parent_id,deactivated FROM public.spaces WHERE id=p_space AND id>0
        UNION ALL SELECT s.id,s.parent_id,s.deactivated FROM public.spaces s JOIN path ON s.id=path.parent_id
    ) SELECT coalesce(bool_and(NOT path.deactivated),false)
      FROM path
$$;
DELETE FROM public.space_hierarchies h WHERE NOT EXISTS (SELECT FROM public.spaces s WHERE s.hierarchy_id=h.id);
ALTER TABLE public.space_hierarchies DROP COLUMN code, DROP COLUMN name, DROP COLUMN deactivated,
    DROP COLUMN deactivation_reason, DROP COLUMN translations;
CREATE FUNCTION public.delete_site_levels() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM public.space_hierarchies WHERE id=OLD.hierarchy_id;
    RETURN NULL;
END $$;
CREATE TRIGGER delete_site_levels AFTER DELETE ON public.spaces
    FOR EACH ROW WHEN (OLD.space_type='site') EXECUTE FUNCTION public.delete_site_levels();

INSERT INTO public.schema_migrations(version) VALUES ('146_site_owned_levels');
COMMIT;
