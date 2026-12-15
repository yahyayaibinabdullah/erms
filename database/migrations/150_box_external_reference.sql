BEGIN;

ALTER TABLE public.physical_boxes ADD COLUMN external_reference text
    CHECK (external_reference IS NULL OR btrim(external_reference) <> '');

CREATE FUNCTION public.physical_box_reference_editable(b public.physical_boxes) RETURNS boolean
LANGUAGE sql STABLE AS $$
    SELECT b.replaced_by_id IS NULL AND CASE WHEN b.site_id IS NULL THEN
        public.physical_box_role_access(b.registering_role_id,'spaces.administer')
    ELSE public.space_site_access(coalesce((SELECT site_id FROM public.spaces WHERE id=b.current_space_id),
                                           b.site_id),'spaces.administer') END
$$;

CREATE OR REPLACE FUNCTION public.guard_box_registration() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    site_key bigint;
    moved boolean;
BEGIN
    site_key:=CASE WHEN TG_OP='DELETE' THEN OLD.site_id ELSE NEW.site_id END;
    IF TG_OP <> 'INSERT' AND OLD.replaced_by_id IS NOT NULL THEN
        RAISE EXCEPTION 'This box is retired' USING ERRCODE='23514';
    END IF;
    IF TG_OP='UPDATE' THEN
        IF ROW(NEW.id,NEW.site_id,NEW.registering_role_id,NEW.scan_id,NEW.date_created) IS DISTINCT FROM
           ROW(OLD.id,OLD.site_id,OLD.registering_role_id,OLD.scan_id,OLD.date_created) THEN
            RAISE EXCEPTION 'The box registration cannot change' USING ERRCODE='23514';
        END IF;
        moved:=ROW(NEW.current_space_id,NEW.assigned_space_id) IS DISTINCT FROM
               ROW(OLD.current_space_id,OLD.assigned_space_id);
        IF NEW.external_reference IS DISTINCT FROM OLD.external_reference THEN
            IF moved OR NEW.replaced_by_id IS NOT NULL OR NOT public.physical_box_reference_editable(OLD) THEN
                RAISE EXCEPTION 'Box administration is required to edit the external reference' USING ERRCODE='42501';
            END IF;
            NEW.version:=OLD.version+1;
            RETURN NEW;
        END IF;
        IF NEW.replaced_by_id IS NOT NULL AND
           (current_setting('app.replacement_box',true) IS DISTINCT FROM NEW.replaced_by_id::text
            OR NEW.current_space_id IS NOT NULL OR NEW.assigned_space_id IS NOT NULL
            OR NOT EXISTS (SELECT FROM public.physical_boxes b WHERE b.id=NEW.replaced_by_id
                  AND b.replaced_by_id IS NULL AND b.current_space_id IS NULL AND b.assigned_space_id IS NULL
                  AND NOT EXISTS (SELECT FROM public.aggregations a WHERE a.current_box_id=b.id OR a.assigned_box_id=b.id))) THEN
            RAISE EXCEPTION 'Select an empty replacement box' USING ERRCODE='23514';
        END IF;
        IF (NOT moved AND NEW.replaced_by_id IS NULL AND NOT (
             coalesce(current_setting('app.replacement_box',true),'')=NEW.id::text AND
             EXISTS (SELECT FROM public.physical_boxes WHERE replaced_by_id=NEW.id))) OR current_setting('app.location_change_authorized',true) IS DISTINCT FROM 'authorized'
           OR nullif(btrim(current_setting('app.change_reason',true)),'') IS NULL THEN
            RAISE EXCEPTION 'Use the box placement command and give a reason' USING ERRCODE='23514';
        END IF;
        IF OLD.site_id IS NULL THEN
            IF NOT public.physical_box_role_access(OLD.registering_role_id,'aggregation.location.change') THEN
                RAISE EXCEPTION 'Box movement requires the registering role' USING ERRCODE='42501';
            END IF;
            SELECT s.site_id INTO NEW.site_id FROM public.spaces s
                WHERE s.id=coalesce(NEW.current_space_id,NEW.assigned_space_id);
        END IF;
        PERFORM public.check_placement_sites(ARRAY[OLD.current_space_id,OLD.assigned_space_id,
             NEW.current_space_id,NEW.assigned_space_id],
             CASE WHEN OLD.current_space_id IS NULL OR NEW.current_space_id IS NULL THEN OLD.site_id END);
        IF OLD.current_space_id IS DISTINCT FROM NEW.current_space_id THEN
            PERFORM public.check_physical_destination(NEW.current_space_id,OLD.assigned_space_id,true,true);
        END IF;
        IF OLD.assigned_space_id IS DISTINCT FROM NEW.assigned_space_id THEN
            PERFORM public.check_physical_destination(NEW.assigned_space_id,NULL,false,true);
        END IF;
        IF current_setting('app.bulk_storage',true) IS DISTINCT FROM 'authorized' AND
           EXISTS(SELECT FROM public.spaces s JOIN public.physical_boxes other
            ON other.id<>NEW.id AND (other.current_space_id=s.id OR other.assigned_space_id=s.id)
            WHERE s.space_type='slot' AND s.id IN (NEW.current_space_id,NEW.assigned_space_id)) THEN
            RAISE EXCEPTION 'The slot is occupied or reserved' USING ERRCODE='23514';
        END IF;
        NEW.version:=OLD.version+1;
        RETURN NEW;
    END IF;
    PERFORM pg_advisory_xact_lock_shared(1163021645,1);
    PERFORM id FROM public.spaces WHERE id=site_key FOR UPDATE;
    IF site_key IS NULL THEN
        IF NOT public.physical_box_role_access(
                CASE WHEN TG_OP='DELETE' THEN OLD.registering_role_id ELSE NEW.registering_role_id END,'spaces.administer') THEN
            RAISE EXCEPTION 'Box registration requires an authorized role' USING ERRCODE='42501';
        END IF;
    ELSIF TG_OP='INSERT' AND NEW.registering_role_id IS NOT NULL THEN
        RAISE EXCEPTION 'Select a Site or a registering role' USING ERRCODE='23514';
    ELSIF NOT public.space_site_access(site_key,'spaces.administer') THEN
        RAISE EXCEPTION 'Site administration required' USING ERRCODE='42501';
    END IF;
    IF TG_OP='DELETE' THEN
        IF OLD.current_space_id IS NOT NULL OR OLD.assigned_space_id IS NOT NULL OR EXISTS(
            SELECT FROM public.aggregations a WHERE a.current_box_id=OLD.id OR a.assigned_box_id=OLD.id) THEN
            RAISE EXCEPTION 'Remove the placement before deleting the box' USING ERRCODE='23514';
        END IF;
        RETURN OLD;
    END IF;
    IF NEW.replaced_by_id IS NOT NULL OR NEW.current_space_id IS NOT NULL OR NEW.assigned_space_id IS NOT NULL THEN
        RAISE EXCEPTION 'Registration does not set a box location' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;

INSERT INTO public.schema_migrations(version) VALUES ('150_box_external_reference');
COMMIT;
