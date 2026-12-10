BEGIN;

ALTER TABLE public.physical_boxes ADD COLUMN version integer NOT NULL DEFAULT 1 CHECK (version>0);
CREATE INDEX physical_box_current_space ON public.physical_boxes(current_space_id) WHERE current_space_id IS NOT NULL;
CREATE INDEX physical_box_assigned_space ON public.physical_boxes(assigned_space_id) WHERE assigned_space_id IS NOT NULL;

CREATE FUNCTION public.space_active_path(p_space bigint) RETURNS boolean LANGUAGE sql STABLE AS $$
    WITH RECURSIVE path AS (
        SELECT id,parent_id,deactivated,hierarchy_id FROM public.spaces WHERE id=p_space AND id>0
        UNION ALL SELECT s.id,s.parent_id,s.deactivated,s.hierarchy_id FROM public.spaces s JOIN path ON s.id=path.parent_id
    ) SELECT coalesce(bool_and(NOT path.deactivated AND NOT h.deactivated),false)
      FROM path JOIN public.space_hierarchies h ON h.id=path.hierarchy_id
$$;

CREATE FUNCTION public.check_physical_destination(p_space bigint, p_home bigint, p_return boolean, p_box boolean)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE dest record;
BEGIN
    IF p_space IS NULL THEN RETURN; END IF;
    SELECT s.*,cfg.publication,cfg.box_usage,h.levels INTO dest FROM public.spaces s
      JOIN public.space_sites cfg ON cfg.id=s.site_id JOIN public.space_hierarchies h ON h.id=s.hierarchy_id
      WHERE s.id=p_space AND s.id>0;
    IF NOT FOUND OR dest.publication<>'published' OR dest.space_type<>dest.levels[cardinality(dest.levels)] THEN
        RAISE EXCEPTION 'Select a published terminal space' USING ERRCODE='23514';
    END IF;
    IF NOT public.space_active_path(p_space) AND NOT (p_return AND p_space IS NOT DISTINCT FROM p_home) THEN
        RAISE EXCEPTION 'This space is deactivated' USING ERRCODE='23514';
    END IF;
    IF (p_box AND dest.box_usage='not_used') OR
       (NOT p_box AND (dest.space_type='slot' OR dest.box_usage='required')) THEN
        RAISE EXCEPTION 'The Site box setting prevents this placement' USING ERRCODE='23514';
    END IF;
END $$;

CREATE FUNCTION public.check_placement_sites(p_spaces bigint[],p_registration bigint DEFAULT NULL)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE item bigint;
BEGIN
    PERFORM pg_advisory_xact_lock_shared(1163021645,1);
    FOR item IN SELECT target FROM (
        SELECT s.site_id AS target FROM public.spaces s WHERE s.id=ANY(p_spaces) AND s.id>0
        UNION SELECT p_registration WHERE p_registration IS NOT NULL) sites ORDER BY target
    LOOP
        PERFORM id FROM public.spaces WHERE id=item FOR UPDATE;
        IF NOT public.space_site_access(item,'aggregation.location.change') THEN
            RAISE EXCEPTION 'Location change requires Site access' USING ERRCODE='42501';
        END IF;
    END LOOP;
END $$;

CREATE OR REPLACE FUNCTION public.guard_box_registration() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    site_key bigint;
    moved boolean;
BEGIN
    site_key:=CASE WHEN TG_OP='DELETE' THEN OLD.site_id ELSE NEW.site_id END;
    IF TG_OP='UPDATE' THEN
        IF ROW(NEW.id,NEW.site_id,NEW.scan_id,NEW.date_created) IS DISTINCT FROM
           ROW(OLD.id,OLD.site_id,OLD.scan_id,OLD.date_created) THEN
            RAISE EXCEPTION 'The box registration cannot change' USING ERRCODE='23514';
        END IF;
        moved:=ROW(NEW.current_space_id,NEW.assigned_space_id) IS DISTINCT FROM
               ROW(OLD.current_space_id,OLD.assigned_space_id);
        IF NOT moved OR current_setting('app.location_change_authorized',true) IS DISTINCT FROM 'authorized'
           OR nullif(btrim(current_setting('app.change_reason',true)),'') IS NULL THEN
            RAISE EXCEPTION 'Use the box placement command and give a reason' USING ERRCODE='23514';
        END IF;
        PERFORM public.check_placement_sites(ARRAY[OLD.current_space_id,OLD.assigned_space_id,
             NEW.current_space_id,NEW.assigned_space_id],
             CASE WHEN OLD.current_space_id IS NULL AND OLD.assigned_space_id IS NULL THEN OLD.site_id END);
        IF OLD.current_space_id IS DISTINCT FROM NEW.current_space_id THEN
            PERFORM public.check_physical_destination(NEW.current_space_id,OLD.assigned_space_id,true,true);
        END IF;
        IF OLD.assigned_space_id IS DISTINCT FROM NEW.assigned_space_id THEN
            PERFORM public.check_physical_destination(NEW.assigned_space_id,NULL,false,true);
        END IF;
        IF EXISTS(SELECT FROM public.spaces s JOIN public.physical_boxes other
            ON other.id<>NEW.id AND (other.current_space_id=s.id OR other.assigned_space_id=s.id)
            WHERE s.space_type='slot' AND s.id IN (NEW.current_space_id,NEW.assigned_space_id)) THEN
            RAISE EXCEPTION 'The slot is occupied or reserved' USING ERRCODE='23514';
        END IF;
        NEW.version:=OLD.version+1;
        RETURN NEW;
    END IF;
    PERFORM pg_advisory_xact_lock_shared(1163021645,1);
    PERFORM id FROM public.spaces WHERE id=site_key FOR UPDATE;
    IF NOT public.space_site_access(site_key,'spaces.administer') THEN
        RAISE EXCEPTION 'Site administration required' USING ERRCODE='42501';
    END IF;
    IF TG_OP='DELETE' THEN
        IF OLD.current_space_id IS NOT NULL OR OLD.assigned_space_id IS NOT NULL THEN
            RAISE EXCEPTION 'Remove the placement before deleting the box' USING ERRCODE='23514';
        END IF;
        RETURN OLD;
    END IF;
    IF NEW.current_space_id IS NOT NULL OR NEW.assigned_space_id IS NOT NULL THEN
        RAISE EXCEPTION 'Registration does not set a box location' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;

INSERT INTO public.schema_migrations(version) VALUES ('137_physical_box_placement');
COMMIT;
