BEGIN;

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
           OR ((NEW.replaced_by_id IS NOT NULL OR current_setting('app.replacement_box',true)=NEW.id::text
                OR (OLD.assigned_space_id IS NOT NULL AND NEW.assigned_space_id IS NULL))
               AND NOT coalesce(current_setting('app.change_reason',true) ~ '[^[:space:]]',false)) THEN
            RAISE EXCEPTION 'Use the box placement command and supply any required reason' USING ERRCODE='23514';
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

CREATE OR REPLACE FUNCTION public.physical_check_unit() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE source record; box record; dest bigint; container bigint; home bigint; old_current bigint; parent_values record; side integer;
BEGIN
    IF TG_OP='UPDATE' THEN
        IF ROW(OLD.current_space_id,OLD.assigned_space_id,OLD.current_box_id,OLD.assigned_box_id)
          IS NOT DISTINCT FROM ROW(NEW.current_space_id,NEW.assigned_space_id,NEW.current_box_id,NEW.assigned_box_id) THEN RETURN NEW; END IF;
        IF OLD.current_space_id IS NULL AND OLD.assigned_space_id IS NULL
           AND OLD.current_box_id IS NULL AND OLD.assigned_box_id IS NULL AND NEW.disposition_status=10 THEN RETURN NEW; END IF;
        IF (disposition_private.destruction_active('finalize',disposition_private.root_id(NEW.id)) OR NOT disposition_private.physical_item_remaining('aggregations',NEW.id))
            AND NEW.current_space_id IS NULL AND NEW.assigned_space_id IS NULL
            AND NEW.current_box_id IS NULL AND NEW.assigned_box_id IS NULL THEN RETURN NEW; END IF;
        IF current_setting('app.location_change_authorized',true) IS DISTINCT FROM 'authorized' THEN
            RAISE EXCEPTION 'Use the location command' USING ERRCODE='23514';
        END IF;
        IF NOT public.current_user_can_aggregation_operation(OLD.id,'aggregation.location.change','aggregation.location.change')
           OR NOT public.user_passes_type_gate(public.current_user_id(),'aggregation',OLD.type_id,OLD.security_level_id,true) THEN
            RAISE EXCEPTION 'Location change requires aggregation access' USING ERRCODE='42501';
        END IF;
        SELECT * INTO source FROM public.physical_location_ids(OLD.id);
        home:=source.assigned_id;
        old_current:=source.current_id;
    ELSIF NEW.current_space_id IS NULL AND NEW.assigned_space_id IS NULL
       AND NEW.current_box_id IS NULL AND NEW.assigned_box_id IS NULL THEN RETURN NEW;
    END IF;
    IF NOT public.user_has_global_privilege(public.current_user_id(),'aggregation.location.change') THEN
        RAISE EXCEPTION 'Location change authority is required' USING ERRCODE='42501';
    END IF;
    IF NEW.medium='digital' OR NOT disposition_private.physical_item_remaining('aggregations',NEW.id) THEN
        RAISE EXCEPTION 'The aggregation has no physical unit' USING ERRCODE='23514';
    END IF;
    SELECT * INTO parent_values FROM public.physical_location_ids(NEW.parent_aggregation_id);
    IF TG_OP='UPDATE' AND (current_setting('app.scan_action',true)='correction'
        OR (OLD.assigned_space_id>0 AND NEW.assigned_space_id IS NULL AND parent_values.assigned_id IS NULL))
        AND NOT coalesce(current_setting('app.change_reason',true) ~ '[^[:space:]]',false) THEN
        RAISE EXCEPTION 'Give a reason for the correction or removal of the assigned location' USING ERRCODE='23514';
    END IF;
    PERFORM public.check_placement_sites(ARRAY[old_current,home,CASE WHEN NEW.current_box_id IS NOT NULL THEN NEW.current_space_id ELSE coalesce(NEW.current_space_id,parent_values.current_id) END,
       coalesce(NEW.assigned_space_id,parent_values.assigned_id)]);
    IF TG_OP='UPDATE' AND OLD.current_box_id IS NOT NULL AND OLD.current_space_id IS NULL THEN
        IF EXISTS (SELECT FROM public.physical_boxes b WHERE b.id=OLD.current_box_id AND b.site_id IS NULL
            AND NOT public.physical_box_role_access(b.registering_role_id,'aggregation.location.change')) THEN
            RAISE EXCEPTION 'Packing requires the registering role' USING ERRCODE='42501';
        END IF;
        PERFORM public.check_placement_sites(ARRAY[b.site_id]) FROM public.physical_boxes b WHERE b.id=OLD.current_box_id;
    END IF;
    FOR side IN 1..2 LOOP
        dest:=CASE side WHEN 1 THEN NEW.current_space_id ELSE NEW.assigned_space_id END;
        container:=CASE side WHEN 1 THEN NEW.current_box_id ELSE NEW.assigned_box_id END;
        IF container IS NOT NULL THEN
            SELECT * INTO box FROM public.physical_boxes WHERE id=container FOR UPDATE;
            IF NOT FOUND OR box.replaced_by_id IS NOT NULL OR (side=2 AND dest IS NULL) OR dest<=0 OR dest IS DISTINCT FROM
               (CASE side WHEN 1 THEN box.current_space_id ELSE box.assigned_space_id END) THEN
                RAISE EXCEPTION 'The box and the aggregation must have the same location' USING ERRCODE='23514';
            END IF;
        END IF;
        IF TG_OP='UPDATE' AND dest IS NOT DISTINCT FROM (CASE side WHEN 1 THEN OLD.current_space_id ELSE OLD.assigned_space_id END)
           AND container IS NOT DISTINCT FROM (CASE side WHEN 1 THEN OLD.current_box_id ELSE OLD.assigned_box_id END) THEN CONTINUE; END IF;
        IF side=1 AND container IS NOT NULL AND dest IS NULL THEN
            IF box.site_id IS NULL THEN
                IF NOT public.physical_box_role_access(box.registering_role_id,'aggregation.location.change') THEN
                    RAISE EXCEPTION 'Packing requires the registering role' USING ERRCODE='42501';
                END IF;
                CONTINUE;
            END IF;
            PERFORM public.check_placement_sites(ARRAY[box.site_id]);
            IF NOT EXISTS(SELECT FROM public.space_sites cfg WHERE cfg.id=box.site_id
                    AND cfg.publication='published' AND cfg.box_usage<>'not_used' AND public.space_active_path(cfg.id)) THEN
                RAISE EXCEPTION 'The registration Site does not accept new box members' USING ERRCODE='23514';
            END IF;
            CONTINUE;
        END IF;
        IF dest IS NULL AND (NEW.current_space_id IS NOT NULL OR NEW.assigned_space_id IS NOT NULL OR NEW.current_box_id IS NOT NULL) THEN
            dest:=CASE side WHEN 1 THEN parent_values.current_id ELSE parent_values.assigned_id END;
            IF dest>0 AND dest IS DISTINCT FROM (CASE side WHEN 1 THEN old_current ELSE home END) THEN
                SELECT CASE side WHEN 1 THEN a.current_box_id ELSE a.assigned_box_id END INTO container
                    FROM public.aggregations a WHERE a.id=CASE side WHEN 1 THEN parent_values.current_source ELSE parent_values.assigned_source END;
                PERFORM public.check_physical_destination(dest,home,side=1,container IS NOT NULL);
            END IF;
            CONTINUE;
        END IF;
        IF dest=-2 THEN
            IF NOT coalesce((CASE WHEN TG_OP='INSERT' THEN current_setting('app.placement_reason',true)
                ELSE current_setting('app.change_reason',true) END) ~ '[^[:space:]]',false) THEN
                RAISE EXCEPTION 'Give a reason for Missing' USING ERRCODE='23514';
            END IF;
        ELSIF dest=-3 AND side=1 AND current_setting('app.physical_custody_change',true)='authorized'
           AND EXISTS(SELECT FROM public.physical_custody WHERE aggregation_id=NEW.id AND received_at IS NULL) THEN
            CONTINUE;
        ELSIF dest<0 THEN
            RAISE EXCEPTION 'This location requires active custody' USING ERRCODE='23514';
        ELSIF dest IS NOT NULL THEN
            PERFORM public.check_physical_destination(dest,home,side=1,container IS NOT NULL);
        END IF;
    END LOOP;
    RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION public.require_physical_request_explanation() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE required boolean;
BEGIN
    IF NEW.reason IS NOT NULL AND NEW.reason ~ '[^[:space:]]' THEN RETURN NEW; END IF;
    required := NEW.action IN ('submit','reject','request_dates','failed_delivery','reject_extension');
    IF NEW.action='cancel' THEN
        SELECT requester_id <> public.current_user_id()
        INTO STRICT required FROM public.physical_requests WHERE id=NEW.request_id;
    ELSIF NEW.action='amend' THEN
        required := OLD.state IN ('approved','preparing');
    ELSIF NEW.action='recall' THEN
        required := OLD.due_at > statement_timestamp();
    END IF;
    IF required THEN
        RAISE EXCEPTION 'An explanation is required for this physical request action' USING ERRCODE='23514';
    END IF;
    NEW.reason := NULL;
    RETURN NEW;
END $$;

INSERT INTO public.schema_migrations(version) VALUES ('164_physical_movement_reasons');
COMMIT;
