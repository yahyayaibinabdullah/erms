BEGIN;

CREATE TABLE public.physical_requests (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    requester_id bigint NOT NULL REFERENCES public.users(id),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE FUNCTION public.protect_physical_request_owner() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='INSERT' AND NEW.requester_id=public.current_user_id()
        AND public.user_has_global_privilege(NEW.requester_id,'physical_requests.create') THEN RETURN NEW; END IF;
    RAISE EXCEPTION 'Request owner cannot change' USING ERRCODE='42501';
END $$;
CREATE TRIGGER protect_physical_request_owner BEFORE INSERT OR UPDATE OR DELETE ON public.physical_requests
    FOR EACH ROW EXECUTE FUNCTION public.protect_physical_request_owner();

CREATE TABLE public.physical_request_lines (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    request_id bigint NOT NULL REFERENCES public.physical_requests(id),
    aggregation_id bigint NOT NULL REFERENCES public.aggregations(id),
    unit_id bigint NOT NULL REFERENCES public.aggregations(id),
    site_id bigint NOT NULL REFERENCES public.space_sites(id),
    recipient_id bigint NOT NULL REFERENCES public.users(id),
    manager_id bigint REFERENCES public.users(id),
    approver_id bigint REFERENCES public.users(id),
    worker_id bigint REFERENCES public.users(id),
    purpose text NOT NULL CHECK (btrim(purpose)<>''),
    instructions text NOT NULL,
    starts_at timestamptz NOT NULL,
    ends_at timestamptz NOT NULL,
    return_at timestamptz NOT NULL,
    proposed_start timestamptz,
    proposed_end timestamptz,
    proposed_return timestamptz,
    approved_days integer CHECK (approved_days>0),
    approved_deadline timestamptz,
    allocation_end timestamptz,
    referred boolean NOT NULL DEFAULT false,
    self_approval boolean NOT NULL DEFAULT false,
    state text NOT NULL DEFAULT 'submitted' CHECK
       (state IN ('submitted','under_review','awaiting_approval','approved','rejected','cancelled')),
    version integer NOT NULL DEFAULT 1,
    action text NOT NULL DEFAULT 'submit',
    reason text NOT NULL CHECK (btrim(reason)<>''),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (starts_at<=ends_at AND ends_at<return_at),
    CHECK (num_nonnulls(proposed_start,proposed_end,proposed_return)=0 OR
       (num_nonnulls(proposed_start,proposed_end,proposed_return)=3 AND state='under_review'
        AND proposed_start<=proposed_end AND proposed_end<proposed_return)),
    CHECK ((state='approved' AND allocation_end>ends_at AND allocation_end IS NOT NULL
        AND num_nonnulls(approved_days,approved_deadline)=1 AND approver_id IS NOT NULL)
      OR (state<>'approved' AND num_nonnulls(allocation_end,approved_days,approved_deadline)=0)),
    EXCLUDE USING gist (unit_id WITH =, tstzrange(starts_at,allocation_end,'[)') WITH &&)
        WHERE (state='approved')
);
CREATE UNIQUE INDEX physical_request_open_item ON public.physical_request_lines(request_id,aggregation_id)
    WHERE state NOT IN ('cancelled','rejected');
CREATE INDEX physical_request_owner ON public.physical_requests(requester_id,id);
CREATE INDEX physical_request_header_lines ON public.physical_request_lines(request_id,id);
CREATE INDEX physical_request_site_queue ON public.physical_request_lines(site_id,state,id);
CREATE INDEX physical_request_recipient_queue ON public.physical_request_lines(recipient_id,id);
CREATE INDEX physical_request_competition ON public.physical_request_lines(unit_id,starts_at)
    WHERE state NOT IN ('cancelled','rejected');

-- Resolve the unit that staff must retrieve. Two units can use the same shelf or box.
CREATE FUNCTION public.physical_request_binding(p_id bigint)
RETURNS TABLE(unit_id bigint,site_id bigint,current_id bigint,loan_days integer)
LANGUAGE sql STABLE AS $$
    WITH RECURSIVE unit AS (
        SELECT a.id,a.parent_aggregation_id,a.medium,a.current_space_id,a.assigned_space_id,0 AS depth
        FROM public.aggregations a WHERE a.id=p_id AND a.medium IN ('physical','mixed')
          AND a.disposition_status<>10 AND disposition_private.physical_item_remaining('aggregations',a.id)
        UNION ALL SELECT a.id,a.parent_aggregation_id,a.medium,a.current_space_id,a.assigned_space_id,u.depth+1
        FROM unit u JOIN public.aggregations a ON a.id=u.parent_aggregation_id
        WHERE NOT (u.medium IN ('physical','mixed') AND num_nonnulls(u.current_space_id,u.assigned_space_id)>0)
    )
    SELECT u.id,s.site_id,loc.current_id,st.loan_days FROM unit u
    CROSS JOIN LATERAL public.physical_location_ids(p_id) loc
    JOIN public.spaces s ON s.id=CASE WHEN loc.current_id>0 THEN loc.current_id ELSE loc.assigned_id END
    JOIN public.space_sites st ON st.id=s.site_id AND st.publication='published'
    WHERE u.medium IN ('physical','mixed') AND num_nonnulls(u.current_space_id,u.assigned_space_id)>0
      AND disposition_private.physical_item_remaining('aggregations',u.id)
$$;

CREATE FUNCTION public.physical_request_people_allowed(p_requester bigint,p_recipient bigint,p_item bigint)
RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT public.user_can_aggregation_operation(p_requester,p_item,'physical_requests.create','aggregation.physical_request.create')
        AND public.user_can_view_aggregation(p_recipient,p_item)
        AND EXISTS (SELECT FROM public.users WHERE id=p_requester AND status='active' AND account_type='person')
        AND EXISTS (SELECT FROM public.users WHERE id=p_recipient AND status='active' AND account_type='person')
$$;

CREATE FUNCTION public.physical_request_staff(p_user bigint,p_site bigint,p_permission text)
RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT public.user_has_global_privilege(p_user,p_permission) AND EXISTS (
        SELECT FROM public.space_site_grants g JOIN public.user_role_assignments a ON a.role_id=g.role_id
        WHERE g.site_id=p_site AND g.permission_code=p_permission AND a.user_id=p_user
          AND public.role_effectively_active(a.role_id) AND a.valid_from<=now()
          AND (a.valid_until IS NULL OR a.valid_until>now()))
$$;

CREATE FUNCTION public.physical_request_line_visible(p_user bigint,p_line bigint)
RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT EXISTS (SELECT FROM public.physical_request_lines l JOIN public.physical_requests h ON h.id=l.request_id
      WHERE l.id=p_line AND public.user_can_view_aggregation(p_user,l.aggregation_id) AND
        (p_user IN (h.requester_id,l.recipient_id) OR public.physical_request_staff(p_user,l.site_id,'physical_requests.manage')
         OR public.physical_request_staff(p_user,l.site_id,'physical_requests.view_all')
         OR (l.referred AND public.physical_request_staff(p_user,l.site_id,'physical_requests.approve'))))
$$;

CREATE TABLE public.physical_request_notices (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    line_id bigint NOT NULL REFERENCES public.physical_request_lines(id) ON DELETE CASCADE,
    version integer NOT NULL,
    kind text NOT NULL,
    user_id bigint NOT NULL REFERENCES public.users(id),
    actor_id bigint NOT NULL REFERENCES public.users(id),
    next_attempt timestamptz NOT NULL DEFAULT now(),
    sent_at timestamptz,
    UNIQUE(line_id,version,kind,user_id)
);
CREATE INDEX physical_request_notice_pending ON public.physical_request_notices(next_attempt,id) WHERE sent_at IS NULL;

CREATE FUNCTION public.guard_physical_request_line() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    who bigint := public.current_user_id();
    requester bigint;
    authority_code text;
    scope record;
BEGIN
    IF TG_OP='DELETE' THEN
        IF EXISTS (SELECT FROM public.disposition_retained_records WHERE resource_kind='aggregation'
                   AND resource_id IN (OLD.aggregation_id,OLD.unit_id)) THEN RETURN OLD; END IF;
    ELSIF public.current_user_id() IS NOT NULL AND
        current_setting('app.physical_request_action',true)=NEW.action THEN
        SELECT requester_id INTO STRICT requester FROM public.physical_requests WHERE id=NEW.request_id;
        IF NOT public.user_can_view_aggregation(who,NEW.aggregation_id) THEN
            RAISE EXCEPTION 'Physical request access denied' USING ERRCODE='42501';
        END IF;
        IF NEW.action IN ('submit','accept','amend') OR (NEW.action='cancel' AND who=requester) THEN
            IF requester<>who THEN RAISE EXCEPTION 'Requester required' USING ERRCODE='42501'; END IF;
        ELSE
            authority_code:=CASE WHEN OLD.state='awaiting_approval' AND NEW.action IN ('approve','reject')
                THEN 'physical_requests.approve' ELSE 'physical_requests.manage' END;
            IF NOT public.physical_request_staff(who,OLD.site_id,authority_code)
                OR NOT public.physical_request_staff(who,NEW.site_id,authority_code) THEN
                RAISE EXCEPTION 'Site authority required' USING ERRCODE='42501';
            END IF;
        END IF;
        IF NEW.action NOT IN ('cancel','reject') THEN
            SELECT * INTO scope FROM public.physical_request_binding(NEW.aggregation_id);
            IF NOT FOUND OR (NEW.unit_id,NEW.site_id) IS DISTINCT FROM (scope.unit_id,scope.site_id)
              OR NOT public.physical_request_people_allowed(requester,NEW.recipient_id,NEW.aggregation_id) THEN
                RAISE EXCEPTION 'Invalid physical request item or recipient' USING ERRCODE='23514';
            END IF;
        END IF;
        IF NEW.action='approve' AND (scope.current_id IS NULL OR scope.current_id<1 OR NEW.approver_id<>who
            OR NEW.self_approval IS DISTINCT FROM (who=requester)
            OR (who=requester AND NOT EXISTS (SELECT FROM public.aggregations a WHERE a.id=NEW.aggregation_id
                 AND public.user_has_governance_clearance(who,a.security_level_id)))) THEN
            RAISE EXCEPTION 'Invalid physical request approval' USING ERRCODE='23514';
        END IF;
        IF TG_OP='UPDATE' AND (NEW.purpose<>OLD.purpose OR NEW.instructions<>OLD.instructions
           OR (OLD.referred AND NOT NEW.referred)
           OR (NEW.recipient_id<>OLD.recipient_id AND NEW.action<>'amend')
           OR ((NEW.starts_at,NEW.ends_at,NEW.return_at) IS DISTINCT FROM (OLD.starts_at,OLD.ends_at,OLD.return_at)
               AND NEW.action NOT IN ('amend','accept'))
           OR (NEW.action='accept' AND (NEW.starts_at,NEW.ends_at,NEW.return_at)
               IS DISTINCT FROM (OLD.proposed_start,OLD.proposed_end,OLD.proposed_return))) THEN
            RAISE EXCEPTION 'Invalid change to request terms' USING ERRCODE='23514';
        END IF;
        IF TG_OP='INSERT' AND NEW.action='submit' AND NEW.version=1 AND NEW.state='submitted' THEN RETURN NEW; END IF;
        IF TG_OP='UPDATE' AND OLD.state NOT IN ('cancelled','rejected') AND NEW.version=OLD.version+1
          AND (NEW.id,NEW.request_id,NEW.aggregation_id)=(OLD.id,OLD.request_id,OLD.aggregation_id)
          AND (CASE NEW.action
              WHEN 'review' THEN OLD.state='submitted' AND NEW.state='under_review'
              WHEN 'queue' THEN OLD.state='under_review' AND NEW.state='under_review'
              WHEN 'propose' THEN OLD.state='under_review' AND NEW.state='under_review'
              WHEN 'accept' THEN OLD.proposed_start IS NOT NULL AND NEW.state='under_review'
              WHEN 'refer' THEN OLD.state='under_review' AND NEW.state='awaiting_approval'
              WHEN 'approve' THEN NEW.state='approved' AND OLD.proposed_start IS NULL AND
                  (OLD.state='awaiting_approval' OR (OLD.state='under_review' AND NOT OLD.referred))
              WHEN 'reject' THEN OLD.state IN ('under_review','awaiting_approval') AND NEW.state='rejected'
              WHEN 'cancel' THEN NEW.state='cancelled'
              WHEN 'amend' THEN NEW.state='submitted'
              ELSE false END) THEN RETURN NEW; END IF;
    END IF;
    RAISE EXCEPTION 'Invalid physical request transition' USING ERRCODE='23514';
END $$;
CREATE TRIGGER guard_physical_request_line BEFORE INSERT OR UPDATE OR DELETE ON public.physical_request_lines
    FOR EACH ROW EXECUTE FUNCTION public.guard_physical_request_line();

CREATE FUNCTION public.record_physical_request_line() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE requester bigint;
BEGIN
    SELECT requester_id INTO STRICT requester FROM public.physical_requests WHERE id=NEW.request_id;
    INSERT INTO public.event_history(entity_type,entity_id,operation,actor_type,actor_user_id,source,request_id,
        correlation_id,after_state)
    SELECT 'aggregation',NEW.aggregation_id,'PHYSICAL_REQUEST_'||upper(NEW.action),'user',public.current_user_id(),
        coalesce(nullif(current_setting('app.event_source',true),''),'api'),
        nullif(current_setting('app.request_id',true),'')::uuid,nullif(current_setting('app.correlation_id',true),'')::uuid,
        to_jsonb(NEW)-'reason'-'unit_id'||jsonb_build_object('physical_request_line_id',NEW.id,
            'requester_id',requester,'request_reason',NEW.reason);
    INSERT INTO public.physical_request_notices(line_id,version,kind,user_id,actor_id)
    WITH people AS (
        SELECT unnest(ARRAY[requester,NEW.recipient_id,NEW.manager_id,NEW.worker_id,NEW.approver_id]) AS id
        UNION SELECT a.user_id FROM public.space_site_grants g JOIN public.user_role_assignments a ON a.role_id=g.role_id
        WHERE g.site_id=NEW.site_id AND (g.permission_code='physical_requests.manage'
              OR (NEW.action='refer' AND g.permission_code='physical_requests.approve'))
          AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
          AND public.role_effectively_active(g.role_id) AND public.user_has_global_privilege(a.user_id,g.permission_code)
    ) SELECT NEW.id,NEW.version,kind,u.id,public.current_user_id() FROM people JOIN public.users u USING(id)
    CROSS JOIN LATERAL (SELECT CASE WHEN NEW.action='submit' THEN 'submitted' WHEN NEW.action='refer' THEN 'referred'
        WHEN NEW.action IN ('approve','reject','cancel') THEN 'decision' ELSE 'changed' END AS kind
        UNION ALL SELECT 'conflict' WHERE NEW.action IN ('submit','queue','amend','propose') AND EXISTS (
         SELECT FROM public.physical_request_lines other WHERE other.unit_id=NEW.unit_id AND other.id<>NEW.id
           AND other.state NOT IN ('cancelled','rejected') AND other.starts_at<coalesce(NEW.proposed_return,NEW.return_at)
           AND coalesce(other.allocation_end,other.return_at)>coalesce(NEW.proposed_start,NEW.starts_at))) kinds
    WHERE u.status='active' AND u.account_type='person'
       AND public.user_can_view_aggregation(u.id,NEW.aggregation_id);
    IF NEW.action IN ('submit','propose','accept','amend') THEN
        -- Each participant receives the reference to their own request.
        INSERT INTO public.physical_request_notices(line_id,version,kind,user_id,actor_id)
        SELECT other.id,other.version,'conflict',u.id,public.current_user_id()
        FROM public.physical_request_lines other JOIN public.physical_requests h ON h.id=other.request_id
        JOIN public.users u ON u.id IN (h.requester_id,other.recipient_id)
        WHERE other.unit_id=NEW.unit_id AND other.id<>NEW.id AND other.state NOT IN ('cancelled','rejected')
          AND other.starts_at<coalesce(NEW.proposed_return,NEW.return_at)
          AND coalesce(other.allocation_end,other.return_at)>coalesce(NEW.proposed_start,NEW.starts_at)
          AND u.status='active' AND u.account_type='person' AND public.user_can_view_aggregation(u.id,other.aggregation_id)
          AND NOT EXISTS(SELECT FROM public.physical_request_notices n WHERE n.line_id=NEW.id
              AND n.version=NEW.version AND n.kind='conflict' AND n.user_id=u.id)
        ON CONFLICT DO NOTHING;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER record_physical_request_line AFTER INSERT OR UPDATE ON public.physical_request_lines
    FOR EACH ROW EXECUTE FUNCTION public.record_physical_request_line();

CREATE FUNCTION public.remove_destroyed_request_lines() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.resource_kind='aggregation' THEN
        DELETE FROM public.physical_request_lines WHERE aggregation_id=NEW.resource_id OR unit_id=NEW.resource_id;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER remove_destroyed_request_lines AFTER INSERT ON public.disposition_retained_records
    FOR EACH ROW EXECUTE FUNCTION public.remove_destroyed_request_lines();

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
        RETURN coalesce((p_before->>'site_id')::bigint,(p_after->>'site_id')::bigint) IS NOT NULL
               AND public.physical_event_sites_visible(p_before,p_after);
    END IF;
    IF p_entity_type='aggregation' AND EXISTS (
        SELECT FROM (VALUES(p_before),(p_after)) history(data) CROSS JOIN LATERAL
          (VALUES ((data->>'current_space_id')::bigint),((data->>'assigned_space_id')::bigint)) places(id)
        WHERE places.id>0 AND public.physical_readable_space(places.id) IS NULL) THEN RETURN false; END IF;
    IF p_entity_type='aggregation' AND (p_before ? 'current_site_id' OR p_before ? 'assigned_site_id'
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
INSERT INTO public.schema_migrations(version) VALUES ('141_physical_requests') ON CONFLICT DO NOTHING;
COMMIT;
