BEGIN;

CREATE TABLE public.physical_boxes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY CHECK (id > 0),
    site_id bigint NOT NULL REFERENCES public.space_sites(id),
    current_space_id bigint REFERENCES public.spaces(id),
    assigned_space_id bigint REFERENCES public.spaces(id),
    code text GENERATED ALWAYS AS ('BX' || lpad(id::text, greatest(6, length(id::text)), '0')) STORED UNIQUE,
    scan_id uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE,
    date_created timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX physical_boxes_site_page ON public.physical_boxes(site_id, id DESC);
CREATE INDEX box_registration_site_history ON public.event_history
    ((coalesce(after_state,before_state)->>'site_id'), occurred_at DESC, id DESC)
    WHERE entity_type='physical_box' AND operation IN ('CREATE','DELETE');
-- Keep each identity in use after the box is removed.
CREATE UNIQUE INDEX box_registered_identity ON public.event_history(entity_id)
    WHERE entity_type='physical_box' AND operation='CREATE';
CREATE UNIQUE INDEX box_registered_scan_id ON public.event_history((after_state->>'scan_id'))
    WHERE entity_type='physical_box' AND operation='CREATE';

CREATE FUNCTION public.guard_box_registration() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    controlling_site bigint;
BEGIN
    controlling_site := CASE WHEN TG_OP='DELETE' THEN OLD.site_id ELSE NEW.site_id END;
    -- Use the same lock order as Site grants.
    PERFORM pg_advisory_xact_lock_shared(1163021645, 1);
    PERFORM id FROM public.spaces WHERE id=controlling_site
        AND public.space_site_access(id,'spaces.administer') FOR UPDATE;
    IF NOT FOUND OR NOT public.space_site_access(controlling_site,'spaces.administer') THEN
        RAISE EXCEPTION 'Site administration required' USING ERRCODE='42501';
    END IF;
    IF TG_OP='DELETE' AND (OLD.current_space_id IS NOT NULL OR OLD.assigned_space_id IS NOT NULL) THEN
        RAISE EXCEPTION 'Remove the placement before deleting the box' USING ERRCODE='23514';
    END IF;
    IF TG_OP <> 'DELETE' AND (NEW.current_space_id IS NOT NULL OR NEW.assigned_space_id IS NOT NULL) THEN
        RAISE EXCEPTION 'Registration does not set a box location' USING ERRCODE='23514';
    END IF;
    IF TG_OP='UPDATE' AND ROW(NEW.id,NEW.site_id,NEW.scan_id,NEW.date_created)
        IS DISTINCT FROM ROW(OLD.id,OLD.site_id,OLD.scan_id,OLD.date_created) THEN
        RAISE EXCEPTION 'The box registration cannot change' USING ERRCODE='23514';
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER guard_box_registration BEFORE INSERT OR UPDATE OR DELETE ON public.physical_boxes
    FOR EACH ROW EXECUTE FUNCTION public.guard_box_registration();
CREATE TRIGGER physical_box_history AFTER INSERT OR UPDATE OR DELETE ON public.physical_boxes
    FOR EACH ROW EXECUTE FUNCTION public.record_space_history('physical_box');

CREATE OR REPLACE FUNCTION public.space_history_snapshot(kind text, snapshot jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE STRICT AS $$
DECLARE
    address text;
BEGIN
    IF kind='physical_box' THEN
        RETURN snapshot || jsonb_build_object('site_address',public.space_full_address((snapshot->>'site_id')::bigint));
    ELSIF kind='space' THEN
        SELECT coalesce(public.space_full_address((snapshot->>'parent_id')::bigint),h.code)
               || '/' || (snapshot->>'code') INTO address
        FROM public.space_hierarchies h WHERE h.id=(snapshot->>'hierarchy_id')::bigint;
    ELSIF kind IN ('space_site','space_site_grant') THEN
        address:=public.space_full_address(
            (CASE WHEN kind='space_site' THEN snapshot->>'id' ELSE snapshot->>'site_id' END)::bigint);
    END IF;
    RETURN snapshot || jsonb_strip_nulls(jsonb_build_object('full_address',address));
END $$;

CREATE OR REPLACE FUNCTION public.current_user_can_view_event_resource(p_entity_type text, p_entity_id bigint, p_before jsonb, p_after jsonb) RETURNS boolean
    LANGUAGE plpgsql STABLE
    AS $_$
DECLARE record_id bigint;
DECLARE historical_site bigint;
DECLARE historical_level_id bigint;
DECLARE disposition_job bigint;
DECLARE proposal_data jsonb;
BEGIN
    IF p_entity_type='space_hierarchy' THEN
        RETURN EXISTS (
            SELECT FROM public.spaces s JOIN public.space_sites cfg ON cfg.id=s.id
            WHERE s.hierarchy_id=p_entity_id AND
              (public.space_site_access(s.id,'spaces.administer') OR
              (cfg.publication='published' AND public.space_site_access(s.id,'spaces.view')))
        );
    ELSIF p_entity_type IN ('space','space_site','space_site_grant','physical_box') THEN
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

INSERT INTO public.schema_migrations(version) VALUES ('136_physical_box_registration');
COMMIT;
