BEGIN;

ALTER TABLE public.physical_boxes ALTER COLUMN site_id DROP NOT NULL,
    ADD COLUMN registering_role_id bigint REFERENCES public.roles(id),
    ADD CONSTRAINT physical_box_control_required CHECK (site_id IS NOT NULL OR registering_role_id IS NOT NULL);

CREATE INDEX physical_boxes_before_site ON public.physical_boxes(registering_role_id, code, id)
    WHERE site_id IS NULL AND replaced_by_id IS NULL;

CREATE FUNCTION public.physical_box_roles(p_permission text) RETURNS SETOF bigint LANGUAGE sql STABLE AS $$
    SELECT DISTINCT r.id FROM public.user_role_assignments a JOIN public.roles r ON r.id=a.role_id
        JOIN public.profile_privileges pp ON pp.profile_id=r.profile_id
        JOIN public.privileges p ON p.id=pp.privilege_id
        WHERE a.user_id=public.current_user_id() AND public.role_effectively_active(r.id)
        AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now()) AND p.code=p_permission
$$;

CREATE FUNCTION public.physical_box_role_access(p_role bigint, p_permission text)
RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT EXISTS (SELECT FROM public.physical_box_roles(p_permission) role_id WHERE role_id=p_role)
$$;

CREATE OR REPLACE FUNCTION public.physical_current_address(p_space bigint,p_box bigint)
RETURNS text LANGUAGE sql STABLE AS $$
    SELECT CASE WHEN p_space IS NOT NULL THEN public.physical_visible_address(p_space)
        WHEN p_box IS NOT NULL AND EXISTS (SELECT FROM public.physical_boxes b
            WHERE b.id=p_box AND (public.physical_site_readable(b.site_id) OR (b.site_id IS NULL AND
                (public.physical_box_role_access(b.registering_role_id,'spaces.view') OR
                 public.physical_box_role_access(b.registering_role_id,'spaces.administer') OR
                 public.physical_box_role_access(b.registering_role_id,'aggregation.location.change')))))
        THEN 'Awaiting box placement' END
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
        IF current_setting('app.location_change_authorized',true) IS DISTINCT FROM 'authorized' OR
           nullif(btrim(current_setting('app.change_reason',true)),'') IS NULL THEN
            RAISE EXCEPTION 'Use the location command and give a reason' USING ERRCODE='23514';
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
            IF nullif(btrim(CASE WHEN TG_OP='INSERT' THEN current_setting('app.placement_reason',true)
                ELSE current_setting('app.change_reason',true) END),'') IS NULL THEN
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

CREATE OR REPLACE FUNCTION public.physical_check_box_load(p_box bigint) RETURNS void LANGUAGE plpgsql AS $$
DECLARE b record;
BEGIN
    IF p_box IS NULL THEN RETURN; END IF;
    SELECT * INTO b FROM public.physical_boxes WHERE id=p_box;
    IF NOT FOUND THEN RETURN; END IF;
    IF EXISTS(SELECT FROM public.aggregations a WHERE
        (a.current_box_id=p_box AND a.current_space_id IS DISTINCT FROM b.current_space_id) OR
        (a.assigned_box_id=p_box AND a.assigned_space_id IS DISTINCT FROM b.assigned_space_id)) THEN
        RAISE EXCEPTION 'The box and its members must move together' USING ERRCODE='23514';
    END IF;
    IF b.current_space_id IS NULL AND EXISTS(SELECT FROM public.aggregations WHERE current_box_id=p_box) THEN
        IF EXISTS(SELECT FROM public.space_sites WHERE id=b.site_id AND box_usage='not_used') THEN
            RAISE EXCEPTION 'The Site does not accept packed boxes' USING ERRCODE='23514';
        END IF;
        IF EXISTS(WITH RECURSIVE contents(id,security_level_id) AS (
                SELECT id,security_level_id FROM public.aggregations WHERE current_box_id=p_box
                UNION ALL SELECT a.id,a.security_level_id FROM contents p JOIN public.aggregations a ON a.parent_aggregation_id=p.id
                    WHERE a.current_box_id IS NULL AND a.current_space_id IS NULL AND a.medium<>'digital'
                    AND disposition_private.physical_item_remaining('aggregations',a.id)
            ), levels AS (SELECT security_level_id FROM contents UNION SELECT r.security_level_id FROM contents p
                JOIN public.records r ON r.aggregation_id=p.id WHERE r.medium<>'digital'
                AND disposition_private.physical_item_remaining('records',r.id))
            SELECT FROM levels JOIN public.security_levels sl ON sl.id=levels.security_level_id
            JOIN public.spaces site ON site.id IN (b.site_id,b.assigned_space_id) JOIN public.security_levels ceiling ON ceiling.id=site.security_level_id
            WHERE sl.level_number>ceiling.level_number) THEN
            RAISE EXCEPTION 'Stored material exceeds the Site security level' USING ERRCODE='23514';
        END IF;
    END IF;
    IF (SELECT count(*) FROM public.aggregations WHERE current_box_id=p_box OR assigned_box_id=p_box)>
       (SELECT min(c.box_limit) FROM public.spaces s JOIN public.space_sites c ON c.id=s.site_id
           WHERE s.id IN (coalesce(b.current_space_id,b.site_id),b.assigned_space_id)) THEN
        RAISE EXCEPTION 'The box has insufficient capacity' USING ERRCODE='23514';
    END IF;
END $$;

CREATE OR REPLACE FUNCTION public.physical_event_sites_visible(p_old jsonb,p_new jsonb) RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT NOT EXISTS (SELECT FROM (VALUES(p_old),(p_new)) snapshot(data)
        WHERE data->>'registering_role_id' IS NOT NULL AND data->>'site_id' IS NULL
          AND NOT (public.physical_box_role_access((data->>'registering_role_id')::bigint,'spaces.administer')
                OR public.physical_box_role_access((data->>'registering_role_id')::bigint,'spaces.view')
                OR public.physical_box_role_access((data->>'registering_role_id')::bigint,'aggregation.location.change')))
        AND NOT EXISTS(SELECT FROM (SELECT DISTINCT x.value::bigint AS site FROM
        (VALUES (p_old),(p_new)) snapshot(data) CROSS JOIN LATERAL jsonb_each_text(coalesce(snapshot.data,'{}')) x
        WHERE x.key IN ('site_id','current_site_id','assigned_site_id') AND x.value IS NOT NULL) sites
        WHERE NOT public.physical_site_readable(site))
$$;

CREATE OR REPLACE FUNCTION public.current_user_can_view_event_resource(p_entity_type text, p_entity_id bigint, p_before jsonb, p_after jsonb) RETURNS boolean
    LANGUAGE plpgsql STABLE
    AS $_$
DECLARE record_id bigint;
DECLARE historical_site bigint;
DECLARE historical_level_id bigint;
DECLARE disposition_job bigint;
DECLARE proposal_data jsonb;
BEGIN
    IF p_entity_type='aggregation' AND p_after ? 'physical_request_line_id'
        AND NOT public.physical_request_line_visible(public.current_user_id(),(p_after->>'physical_request_line_id')::bigint) THEN
        RETURN false;
    END IF;
    IF p_entity_type='physical_box' THEN
        RETURN coalesce(p_before->>'site_id',p_after->>'site_id',p_before->>'registering_role_id',p_after->>'registering_role_id') IS NOT NULL
               AND public.physical_event_sites_visible(p_before,p_after);
    END IF;
    IF p_entity_type='aggregation' AND EXISTS (
        SELECT FROM (VALUES(p_before),(p_after)) history(data) CROSS JOIN LATERAL
          (VALUES ((data->>'current_space_id')::bigint),((data->>'assigned_space_id')::bigint)) places(id)
        WHERE places.id>0 AND public.physical_readable_space(places.id) IS NULL) THEN RETURN false; END IF;
    IF p_entity_type='aggregation' AND (p_before ? 'registering_role_id' OR p_after ? 'registering_role_id' OR p_before ? 'current_site_id' OR p_before ? 'assigned_site_id'
        OR p_after ? 'current_site_id' OR p_after ? 'assigned_site_id')
        AND NOT public.physical_event_sites_visible(p_before,p_after) THEN RETURN false; END IF;
    IF p_entity_type='space_hierarchy' THEN
        RETURN EXISTS (
            SELECT FROM public.spaces s JOIN public.space_sites cfg ON cfg.id=s.id
            WHERE s.hierarchy_id=p_entity_id AND
              (public.space_site_access(s.id,'spaces.administer') OR
              (cfg.publication='published' AND public.space_site_access(s.id,'spaces.view')))
        );
    ELSIF p_entity_type IN ('space','space_site','space_site_grant') THEN
        historical_site:=CASE WHEN p_entity_type='space_site' THEN p_entity_id
            ELSE (coalesce(p_after,p_before)->>'site_id')::bigint END;
        RETURN public.space_site_access(historical_site,'spaces.administer') OR
          (p_entity_type<>'space_site_grant' AND public.space_site_access(historical_site,'spaces.view')
           AND EXISTS (SELECT FROM public.space_sites cfg WHERE cfg.id=historical_site AND cfg.publication='published'));
    END IF;
 IF p_entity_type IN ('aggregation','record') AND EXISTS(SELECT 1 FROM disposition_retained_records WHERE resource_kind=p_entity_type AND resource_id=p_entity_id) THEN RETURN disposition_private.retained_access(p_entity_type,p_entity_id,true) OR disposition_private.retained_access(p_entity_type,p_entity_id,false); END IF;

 IF p_entity_type='aggregation' AND p_after ? 'recovery_job_id' THEN
  IF NOT disposition_private.recovery_unit_visible(p_entity_id) THEN RETURN false; END IF;
  IF NOT EXISTS(SELECT 1 FROM disposition_job_documents d WHERE d.id=(p_after->>'certificate_document_id')::bigint AND current_user_can_view_record(d.record_id) AND current_user_can_list_record_components(d.record_id)) THEN RETURN false; END IF;
 END IF;
 IF p_entity_type='disposition_job' AND COALESCE(p_after,p_before) ? 'certificate_document_id' AND NOT EXISTS(SELECT 1 FROM disposition_job_documents d WHERE d.id=(COALESCE(p_after,p_before)->>'certificate_document_id')::bigint AND current_user_can_view_record(d.record_id) AND current_user_can_list_record_components(d.record_id)) THEN RETURN false; END IF;
  IF p_entity_type='disposition_job' AND COALESCE(p_after,p_before) ? 'request_document_id' THEN
    IF EXISTS(SELECT 1 FROM disposition_job_documents d WHERE d.id IN (
      (COALESCE(p_after,p_before)->>'request_document_id')::bigint,
      (COALESCE(p_after,p_before)->>'approval_letter_document_id')::bigint,
      (COALESCE(p_after,p_before)->>'rejection_letter_document_id')::bigint)
      AND (NOT current_user_can_view_record(d.record_id) OR NOT current_user_can_list_record_components(d.record_id))) THEN RETURN false; END IF;
  END IF;

  IF p_entity_type='disposition_review_proposal' THEN
   SELECT job_id INTO disposition_job FROM disposition_review_proposals WHERE id=p_entity_id;
   RETURN disposition_job IS NOT NULL AND disposition_private.proposal_visible(p_before) AND disposition_private.proposal_visible(p_after)
    AND current_user_can_view_event_resource('disposition_job',disposition_job,NULL,NULL);
  ELSIF p_entity_type='disposition_review_note' THEN
   SELECT job_id INTO disposition_job FROM disposition_review_notes WHERE id=p_entity_id;
   RETURN disposition_job IS NOT NULL AND current_user_can_view_event_resource('disposition_job',disposition_job,NULL,NULL);
  END IF;
  FOR proposal_data IN SELECT value FROM jsonb_array_elements(COALESCE(p_before->'proposal_snapshot','[]')) UNION ALL SELECT value FROM jsonb_array_elements(COALESCE(p_after->'proposal_snapshot','[]')) LOOP
   IF NOT disposition_private.proposal_visible(proposal_data) THEN RETURN false; END IF;
  END LOOP;
  IF p_entity_type IN ('disposition_job','disposition_job_membership','disposition_task','disposition_review_round','disposition_review_decision','disposition_job_document') THEN
    CASE p_entity_type
    WHEN 'disposition_job' THEN disposition_job:=p_entity_id;
    WHEN 'disposition_job_membership' THEN SELECT job_id INTO disposition_job FROM disposition_job_memberships WHERE id=p_entity_id;
    WHEN 'disposition_task' THEN SELECT job_id INTO disposition_job FROM disposition_tasks WHERE id=p_entity_id;
    WHEN 'disposition_review_round' THEN SELECT job_id INTO disposition_job FROM disposition_review_rounds WHERE id=p_entity_id;
    WHEN 'disposition_review_decision' THEN SELECT job_id INTO disposition_job FROM disposition_review_decisions WHERE id=p_entity_id;
    WHEN 'disposition_job_document' THEN
      SELECT job_id,d.record_id INTO disposition_job,record_id FROM disposition_job_documents d WHERE id=p_entity_id;
      IF record_id IS NOT NULL AND NOT current_user_can_view_record(record_id) THEN RETURN false; END IF;
      IF EXISTS(SELECT 1 FROM disposition_job_documents d JOIN disposition_job_documents previous ON previous.id=d.supersedes_document_id
        WHERE d.id=p_entity_id AND NOT current_user_can_view_record(previous.record_id)) THEN RETURN false; END IF;
    END CASE;
    IF disposition_job IS NULL OR NOT EXISTS(SELECT 1 FROM disposition_jobs WHERE id=disposition_job) THEN RETURN false; END IF;
    -- Historical snapshots may identify former members and their descendants.
    -- Apply existing whole-event redaction if any protected resource is hidden.
    RETURN NOT EXISTS(SELECT 1 FROM disposition_job_memberships m
      CROSS JOIN LATERAL disposition_private.unit_ids(m.root_aggregation_id) unit(id)
      WHERE m.job_id=disposition_job AND (NOT disposition_private.history_resource_access(current_user_id(),'aggregation',unit.id)
        OR EXISTS(SELECT 1 FROM records r WHERE r.aggregation_id=unit.id AND NOT disposition_private.history_resource_access(current_user_id(),'record',r.id))));
  END IF;
  IF p_entity_type IN ('aggregation_relationship','record_relationship') THEN
    IF p_entity_type='aggregation_relationship' THEN
      RETURN current_user_can_view_aggregation((COALESCE(p_after,p_before)->>'source_id')::bigint)
         AND current_user_can_view_aggregation((COALESCE(p_after,p_before)->>'target_id')::bigint);
    END IF;
    RETURN current_user_can_view_record((COALESCE(p_after,p_before)->>'source_id')::bigint)
       AND current_user_can_view_record((COALESCE(p_after,p_before)->>'target_id')::bigint);
  END IF;
  IF p_entity_type='aggregation' THEN
    IF EXISTS (SELECT 1 FROM aggregations WHERE id=p_entity_id) THEN
      IF p_before->>'type_id' IS NOT NULL OR p_after->>'type_id' IS NOT NULL
         OR EXISTS (SELECT FROM aggregations WHERE id=p_entity_id AND type_id IS NOT NULL) THEN
          RETURN current_user_can_aggregation_operation(p_entity_id,'audit.view','aggregation.history.view');
      END IF;
      RETURN current_user_can_view_aggregation(p_entity_id);
    END IF;
    historical_level_id := COALESCE(
      CASE WHEN (p_before->>'security_level_id') ~ '^[0-9]+$' THEN (p_before->>'security_level_id')::bigint END,
      CASE WHEN (p_after->>'security_level_id') ~ '^[0-9]+$' THEN (p_after->>'security_level_id')::bigint END
    );
  ELSIF p_entity_type='record' THEN
    IF EXISTS (SELECT 1 FROM records WHERE id=p_entity_id) THEN
      IF p_before->>'type_id' IS NOT NULL OR p_after->>'type_id' IS NOT NULL
         OR EXISTS (SELECT FROM records WHERE id=p_entity_id AND type_id IS NOT NULL) THEN
          RETURN current_user_can_record_operation(p_entity_id,'audit.view','record.history.view');
      END IF;
      RETURN current_user_can_view_record(p_entity_id);
    END IF;
    historical_level_id := COALESCE(
      CASE WHEN (p_before->>'security_level_id') ~ '^[0-9]+$' THEN (p_before->>'security_level_id')::bigint END,
      CASE WHEN (p_after->>'security_level_id') ~ '^[0-9]+$' THEN (p_after->>'security_level_id')::bigint END
    );
  ELSIF p_entity_type IN ('digital_component','record_component') THEN
    SELECT component.record_id INTO record_id FROM digital_components component WHERE component.id=p_entity_id;
    IF record_id IS NULL THEN
      record_id := COALESCE(
        CASE WHEN (p_after->>'record_id') ~ '^[0-9]+$' THEN (p_after->>'record_id')::bigint END,
        CASE WHEN (p_before->>'record_id') ~ '^[0-9]+$' THEN (p_before->>'record_id')::bigint END
      );
    END IF;
    RETURN record_id IS NOT NULL AND (current_user_can_view_record(record_id) OR disposition_private.retained_access('record',record_id,true) OR disposition_private.retained_access('record',record_id,false));
  ELSE
    RETURN true;
  END IF;
  IF historical_level_id IS NOT NULL THEN
    -- A deleted resource has no live row. Its final assignment still governs
    -- access to its history, alongside the original historical-clearance rule.
    IF EXISTS (SELECT 1 FROM event_history e WHERE e.entity_type=p_entity_type AND e.entity_id=p_entity_id
               AND e.operation='DELETE' AND e.before_state->>'type_id' IS NOT NULL
               AND NOT user_passes_type_gate(current_user_id(),p_entity_type,(e.before_state->>'type_id')::bigint,
                                              (e.before_state->>'security_level_id')::bigint,false)) THEN RETURN false; END IF;
    RETURN user_has_global_privilege(current_user_id(),'audit.view') AND EXISTS (
      SELECT 1 FROM user_role_assignments assignment
      JOIN roles role ON role.id=assignment.role_id
      JOIN security_levels role_level ON role_level.id=role.security_level_id
      JOIN security_levels required ON required.id=historical_level_id
      WHERE assignment.user_id=current_user_id()
        AND assignment.valid_from<=CURRENT_TIMESTAMP
        AND (assignment.valid_until IS NULL OR assignment.valid_until>CURRENT_TIMESTAMP)
        AND role_effectively_active(role.id)
        AND role_level.level_number>=required.level_number
    );
  END IF;
  RETURN false;
END $_$;

INSERT INTO public.schema_migrations(version) VALUES ('149_box_registration_before_site');
COMMIT;
