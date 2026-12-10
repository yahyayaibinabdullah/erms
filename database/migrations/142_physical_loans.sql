BEGIN;
ALTER TABLE public.physical_request_lines
    ADD COLUMN dispatched_at timestamptz,
    ADD COLUMN due_at timestamptz,
    ADD COLUMN received_at timestamptz,
    ADD COLUMN sender_id bigint REFERENCES public.users(id),
    ADD COLUMN handed_to_id bigint REFERENCES public.users(id),
    ADD COLUMN received_by_id bigint REFERENCES public.users(id),
    ADD COLUMN condition_on_return text,
    ADD COLUMN discrepancies text,
    ADD COLUMN next_action text,
    ADD COLUMN recalled_at timestamptz,
    ADD COLUMN requested_extension timestamptz,
    ADD COLUMN reminder_days integer[],
    ADD COLUMN overdue_days integer CHECK (overdue_days>0),
    ADD COLUMN escalation_days integer CHECK (escalation_days>0),
    ADD COLUMN observed_at timestamptz;

-- Replace the Phase 6 checks that apply only before dispatch.
DO $$
DECLARE entry record;
BEGIN
    FOR entry IN SELECT conname FROM pg_constraint WHERE conrelid='public.physical_request_lines'::regclass
        AND (contype='x' OR conname='physical_request_lines_state_check'
          OR (contype='c' AND pg_get_constraintdef(oid) LIKE '%num_nonnulls(allocation_end,%')) LOOP
        EXECUTE format('ALTER TABLE public.physical_request_lines DROP CONSTRAINT %I',entry.conname);
    END LOOP;
END $$;
ALTER TABLE public.physical_request_lines
    ADD CONSTRAINT request_state_valid CHECK (state IN ('submitted','under_review','awaiting_approval','approved',
        'preparing','in_transit','on_loan','return_in_transit','received','reshelved','rejected','cancelled')),
    ADD CONSTRAINT request_allocation_valid CHECK (
        (state IN ('approved','preparing','in_transit','on_loan','return_in_transit','received','reshelved')
            AND allocation_end IS NOT NULL AND allocation_end>starts_at
            AND num_nonnulls(approved_days,approved_deadline)=1 AND approver_id IS NOT NULL)
        OR (state IN ('submitted','under_review','awaiting_approval','cancelled','rejected')
            AND num_nonnulls(allocation_end,approved_days,approved_deadline)=0)),
    ADD CONSTRAINT request_custody_dates CHECK (
        (state IN ('in_transit','on_loan','return_in_transit','received','reshelved'))=(dispatched_at IS NOT NULL)
        AND (due_at IS NOT NULL)=(dispatched_at IS NOT NULL) AND due_at>dispatched_at
        AND (state IN ('received','reshelved'))=(received_at IS NOT NULL) AND received_at>=dispatched_at),
    ADD CONSTRAINT request_exclusive_allocation EXCLUDE USING gist
        (unit_id WITH =,tstzrange(starts_at,allocation_end,'[)') WITH &&)
        WHERE (state IN ('approved','preparing','in_transit','on_loan','return_in_transit','received'));
CREATE UNIQUE INDEX physical_unit_outstanding ON public.physical_request_lines(unit_id)
    WHERE state IN ('in_transit','on_loan','return_in_transit','received');

ALTER TABLE public.physical_custody ADD COLUMN line_id bigint UNIQUE REFERENCES public.physical_request_lines(id) ON DELETE CASCADE;

CREATE TABLE public.physical_loan_alarms (
    line_id bigint NOT NULL REFERENCES public.physical_request_lines(id) ON DELETE CASCADE,
    kind text NOT NULL CHECK (kind IN ('advance','due','overdue','escalation')),
    scheduled_at timestamptz NOT NULL,
    PRIMARY KEY(line_id,kind,scheduled_at)
);
CREATE INDEX physical_loan_alarm_time ON public.physical_loan_alarms(scheduled_at,line_id);
ALTER TABLE public.physical_request_notices ALTER COLUMN actor_id DROP NOT NULL,
    ADD COLUMN occurrence timestamptz;
ALTER TABLE public.physical_request_notices DROP CONSTRAINT physical_request_notices_line_id_version_kind_user_id_key;
CREATE UNIQUE INDEX physical_notice_transition ON public.physical_request_notices(line_id,version,kind,user_id) WHERE occurrence IS NULL;
CREATE UNIQUE INDEX physical_notice_occurrence ON public.physical_request_notices(line_id,kind,user_id,occurrence) WHERE occurrence IS NOT NULL;

ALTER TABLE public.physical_scan_sessions DROP CONSTRAINT physical_scan_sessions_action_check,
    ADD CHECK (action IN ('inventory','move','replace','reprint','pick','dispatch','handover','receive','reshelve'));
ALTER TABLE public.physical_scan_items ADD COLUMN request_line_id bigint REFERENCES public.physical_request_lines(id) ON DELETE CASCADE,
    ADD COLUMN expected_version integer, ADD COLUMN expected_unit_version integer, ADD COLUMN box_label uuid REFERENCES public.physical_scan_labels(identifier);
ALTER TABLE public.physical_scan_sessions ADD COLUMN recipient_badge uuid REFERENCES public.physical_scan_labels(identifier);

CREATE FUNCTION public.physical_loan_worker(p_user bigint,p_site bigint,p_item bigint) RETURNS boolean
LANGUAGE sql STABLE AS $$
    SELECT public.physical_request_staff(p_user,p_site,'physical_requests.fulfil')
        AND public.user_can_aggregation_operation(p_user,p_item,'physical_requests.fulfil','aggregation.physical_request.fulfil')
$$;

CREATE FUNCTION public.physical_escalation_manager(p_user bigint,p_item bigint,p_site bigint) RETURNS boolean
LANGUAGE sql STABLE AS $$
    SELECT EXISTS (SELECT FROM public.user_role_assignments a JOIN public.roles r ON r.id=a.role_id
        JOIN public.profiles p ON p.id=r.profile_id JOIN public.security_levels clearance ON clearance.id=r.security_level_id
        JOIN public.aggregations item ON item.id=p_item JOIN public.security_levels required ON required.id=item.security_level_id
        WHERE a.user_id=p_user AND r.is_information_governance AND p.code='INFO_GOV_MGR'
          AND public.role_effectively_active(r.id) AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
          AND clearance.level_number>=required.level_number) AND public.user_can_view_aggregation(p_user,p_item)
        AND EXISTS (SELECT FROM public.space_site_grants g WHERE g.site_id=p_site
            AND g.permission_code IN ('physical_requests.manage','physical_requests.approve','physical_requests.view_all','spaces.administer')
            AND public.physical_request_staff(p_user,p_site,g.permission_code))
$$;

CREATE FUNCTION public.notify_physical_loan(p_line bigint,p_kind text,p_at timestamptz DEFAULT NULL)
RETURNS void LANGUAGE sql AS $$
    WITH line AS (SELECT l.*,h.requester_id FROM public.physical_request_lines l JOIN public.physical_requests h ON h.id=l.request_id
        WHERE l.id=p_line), people AS (
        SELECT unnest(ARRAY[l.requester_id,l.recipient_id,l.manager_id,l.approver_id,l.sender_id,l.handed_to_id,l.received_by_id,l.worker_id,c.custodian_id]) AS id
        FROM line l LEFT JOIN public.physical_custody c ON c.line_id=l.id WHERE p_kind NOT IN ('escalation','review_required')
        UNION SELECT a.user_id FROM line l JOIN public.space_site_grants g ON g.site_id=l.site_id
        JOIN public.user_role_assignments a ON a.role_id=g.role_id WHERE g.permission_code IN ('physical_requests.manage','spaces.administer')
            AND p_kind<>'escalation' AND public.physical_request_staff(a.user_id,l.site_id,g.permission_code)
        UNION SELECT a.user_id FROM line l JOIN public.roles r ON r.is_information_governance
        JOIN public.user_role_assignments a ON a.role_id=r.id WHERE p_kind='escalation' AND public.physical_escalation_manager(a.user_id,l.aggregation_id,l.site_id)
    ) INSERT INTO public.physical_request_notices(line_id,version,kind,user_id,actor_id,occurrence)
    SELECT l.id,l.version,p_kind,u.id,CASE WHEN p_kind IN ('advance','due','overdue','escalation') THEN NULL ELSE public.current_user_id() END,p_at
    FROM line l CROSS JOIN people JOIN public.users u ON u.id=people.id AND u.status='active' AND u.account_type='person'
    WHERE public.user_can_view_aggregation(u.id,l.aggregation_id) ON CONFLICT DO NOTHING
$$;

CREATE FUNCTION public.refresh_physical_loan_alarms(line public.physical_request_lines) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM public.physical_loan_alarms WHERE line_id=line.id;
    DELETE FROM public.physical_request_notices WHERE line_id=line.id AND sent_at IS NULL AND kind IN ('advance','due','overdue','escalation');
    IF line.received_at IS NULL THEN
        INSERT INTO public.physical_loan_alarms SELECT line.id,CASE WHEN n=0 THEN 'due' ELSE 'advance' END,
            line.due_at-n*interval '24 hours' FROM unnest(line.reminder_days) n
            WHERE line.due_at-n*interval '24 hours'>=line.updated_at ON CONFLICT DO NOTHING;
        INSERT INTO public.physical_loan_alarms VALUES(line.id,'overdue',line.due_at+line.overdue_days*interval '24 hours'),
            (line.id,'escalation',line.due_at+line.escalation_days*interval '24 hours');
    END IF;
END $$;

CREATE FUNCTION public.guard_physical_loan_change(prior public.physical_request_lines, next public.physical_request_lines)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE who bigint:=public.current_user_id(); requester bigint; allowed boolean; custody public.physical_custody;
BEGIN
    IF who IS NULL OR current_setting('app.physical_request_action',true) IS DISTINCT FROM next.action
       OR next.version<>prior.version+1 OR (next.id,next.request_id,next.aggregation_id,next.unit_id,next.site_id,next.recipient_id,
          next.starts_at,next.ends_at,next.approver_id,next.approved_deadline,next.approved_days,next.referred)
          IS DISTINCT FROM (prior.id,prior.request_id,prior.aggregation_id,prior.unit_id,prior.site_id,prior.recipient_id,
          prior.starts_at,prior.ends_at,prior.approver_id,prior.approved_deadline,prior.approved_days,prior.referred) THEN
        RAISE EXCEPTION 'Invalid loan command' USING ERRCODE='23514';
    END IF;
    SELECT requester_id INTO STRICT requester FROM public.physical_requests WHERE id=next.request_id;
    IF next.action IN ('recall','extend','approve_extension','reject_extension') THEN
        allowed:=public.physical_request_staff(who,next.site_id,CASE WHEN prior.referred AND next.action IN ('approve_extension','reject_extension')
               THEN 'physical_requests.approve' ELSE 'physical_requests.manage' END)
               AND public.user_can_view_aggregation(who,next.aggregation_id);
    ELSE
        allowed:=public.physical_loan_worker(who,next.site_id,next.aggregation_id) AND public.physical_loan_worker(who,next.site_id,next.unit_id)
            AND next.worker_id=who;
    END IF;
    IF NOT coalesce(allowed,false) THEN RAISE EXCEPTION 'Loan authority required' USING ERRCODE='42501'; END IF;
    IF next.action IN ('dispatch','pick','handover','approve_extension') AND
        (NOT public.physical_request_people_allowed(requester,next.recipient_id,next.aggregation_id)
         OR NOT disposition_private.physical_item_remaining('aggregations',next.aggregation_id)
         OR NOT disposition_private.physical_item_remaining('aggregations',next.unit_id)
         OR NOT public.user_can_view_aggregation(next.recipient_id,next.unit_id)) THEN
        RAISE EXCEPTION 'Loan is unavailable' USING ERRCODE='23514';
    END IF;
    SELECT * INTO custody FROM public.physical_custody WHERE line_id=next.id;
    allowed:=CASE next.action
        WHEN 'pick' THEN prior.state='approved' AND next.state='preparing'
        WHEN 'dispatch' THEN prior.state IN ('approved','preparing') AND next.state='in_transit' AND next.sender_id=who
          AND next.dispatched_at BETWEEN prior.starts_at AND prior.ends_at AND custody.received_at IS NULL
          AND custody.dispatched_at=next.dispatched_at AND custody.aggregation_id=next.unit_id
          AND EXISTS (SELECT FROM public.aggregations WHERE id=next.unit_id AND current_space_id=-3 AND current_box_id IS NULL)
        WHEN 'handover' THEN prior.state='in_transit' AND next.state='on_loan' AND next.handed_to_id=next.recipient_id
          AND custody.custodian_id=next.recipient_id
        WHEN 'failed_delivery' THEN prior.state='in_transit' AND next.state=prior.state AND btrim(next.next_action)<>''
        WHEN 'return_transit' THEN prior.state IN ('in_transit','on_loan') AND next.state='return_in_transit'
        WHEN 'receive' THEN prior.state IN ('on_loan','in_transit','return_in_transit') AND next.state='received'
          AND next.received_by_id=who AND btrim(next.condition_on_return)<>''
        WHEN 'reshelve' THEN prior.state='received' AND next.state='reshelved' AND custody.received_at IS NOT NULL
          AND EXISTS (SELECT FROM public.physical_location_ids(next.unit_id) WHERE current_id=assigned_id AND current_id>0)
        WHEN 'recall' THEN prior.state IN ('in_transit','on_loan','return_in_transit') AND next.state=prior.state
        WHEN 'extend' THEN prior.state IN ('in_transit','on_loan') AND next.state=prior.state AND next.requested_extension>prior.due_at
        WHEN 'reject_extension' THEN prior.requested_extension IS NOT NULL AND next.state=prior.state AND next.requested_extension IS NULL
        WHEN 'approve_extension' THEN prior.state IN ('in_transit','on_loan') AND next.state=prior.state
          AND next.due_at=prior.requested_extension AND next.requested_extension IS NULL
          AND (who<>requester OR public.user_has_governance_clearance(who,(SELECT security_level_id FROM public.aggregations WHERE id=next.aggregation_id)))
        ELSE false END;
    IF NOT coalesce(allowed,false) THEN RAISE EXCEPTION 'Invalid loan transition' USING ERRCODE='23514'; END IF;
END $$;

-- A storage command can change the home of a unit on loan. Only a loan command can change its custody.
CREATE FUNCTION public.protect_loan_placement() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (OLD.current_space_id,OLD.current_box_id) IS DISTINCT FROM (NEW.current_space_id,NEW.current_box_id)
        AND EXISTS(SELECT FROM public.physical_request_lines WHERE unit_id=NEW.id AND state IN ('in_transit','on_loan','return_in_transit','received'))
        AND current_setting('app.physical_custody_change',true) IS DISTINCT FROM 'authorized'
        AND disposition_private.physical_item_remaining('aggregations',NEW.id)
        AND NOT disposition_private.destruction_active('finalize',disposition_private.root_id(NEW.id)) THEN
        RAISE EXCEPTION 'Use the loan return workflow' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER protect_loan_placement BEFORE UPDATE OF current_space_id,current_box_id ON public.aggregations
FOR EACH ROW EXECUTE FUNCTION public.protect_loan_placement();

CREATE FUNCTION public.notify_changed_loan_home() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE line bigint;
BEGIN
    IF (coalesce(NEW.metadata->'old'->>'assigned_address',''),coalesce(NEW.metadata->'old'->>'assigned_box_code',''))
        IS DISTINCT FROM (coalesce(NEW.metadata->'new'->>'assigned_address',''),coalesce(NEW.metadata->'new'->>'assigned_box_code','')) THEN
        FOR line IN SELECT id FROM public.physical_request_lines WHERE unit_id=NEW.entity_id AND dispatched_at IS NOT NULL AND state<>'reshelved' LOOP
            PERFORM public.notify_physical_loan(line,'home_changed',NEW.occurred_at);
        END LOOP;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER notify_changed_loan_home AFTER INSERT ON public.event_history FOR EACH ROW
WHEN (NEW.entity_type='aggregation' AND NEW.operation='RESOURCE_LOCATION_CHANGED') EXECUTE FUNCTION public.notify_changed_loan_home();
CREATE TABLE public.physical_loan_reviews (
    line_id bigint PRIMARY KEY REFERENCES public.physical_request_lines(id) ON DELETE CASCADE
);

-- The retained event header records outstanding custody without naming the borrower or destination.
CREATE OR REPLACE FUNCTION public.remove_destroyed_request_lines() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.resource_kind='aggregation' THEN
        INSERT INTO public.event_history(entity_type,entity_id,operation,actor_type,actor_user_id,source)
        SELECT 'aggregation',NEW.resource_id,'PHYSICAL_LOAN_OUTSTANDING_AT_DESTRUCTION','user',public.current_user_id(),
            coalesce(nullif(current_setting('app.event_source',true),''),'api')
        FROM public.physical_request_lines WHERE (aggregation_id=NEW.resource_id OR unit_id=NEW.resource_id)
            AND dispatched_at IS NOT NULL AND received_at IS NULL;
        DELETE FROM public.physical_scan_items i USING public.physical_request_lines l
            WHERE i.request_line_id=l.id AND (l.aggregation_id=NEW.resource_id OR l.unit_id=NEW.resource_id);
        DELETE FROM public.physical_request_lines WHERE aggregation_id=NEW.resource_id OR unit_id=NEW.resource_id;
    END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION public.guard_loan_custody() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE item public.physical_request_lines; key bigint; operation text:=current_setting('app.physical_request_action',true);
BEGIN
    key:=CASE WHEN TG_OP='INSERT' THEN NEW.line_id ELSE OLD.line_id END;
    IF key IS NULL THEN
        IF TG_OP='UPDATE' AND NEW.line_id IS NOT NULL THEN
            RAISE EXCEPTION 'Start a new loan custody record' USING ERRCODE='23514';
        END IF;
        IF TG_OP='DELETE' THEN RETURN OLD; END IF;
        RETURN NEW;
    END IF;
    IF TG_OP='DELETE' THEN
        IF disposition_private.destruction_active('finalize',disposition_private.root_id(OLD.aggregation_id))
            OR EXISTS(SELECT FROM public.disposition_retained_records WHERE resource_kind='aggregation' AND resource_id=OLD.aggregation_id)
            THEN RETURN OLD; END IF;
        RAISE EXCEPTION 'Keep loan custody evidence' USING ERRCODE='23514';
    END IF;
    SELECT * INTO item FROM public.physical_request_lines WHERE id=key;
    IF current_setting('app.physical_loan_line',true) IS DISTINCT FROM key::text OR NEW.line_id IS DISTINCT FROM key
        OR NEW.aggregation_id IS DISTINCT FROM item.unit_id OR operation IS NULL
        OR NOT public.physical_loan_worker(public.current_user_id(),item.site_id,item.unit_id)
        OR NOT public.physical_loan_worker(public.current_user_id(),item.site_id,item.aggregation_id)
        OR (TG_OP='INSERT' AND operation<>'dispatch')
        OR (TG_OP='UPDATE' AND (operation NOT IN ('handover','return_transit','receive','reshelve')
            OR NEW.dispatched_at<>OLD.dispatched_at OR (OLD.received_at IS NOT NULL AND operation<>'reshelve'))) THEN
        RAISE EXCEPTION 'Use the loan custody command' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER guard_loan_custody BEFORE INSERT OR UPDATE OR DELETE ON public.physical_custody
FOR EACH ROW EXECUTE FUNCTION public.guard_loan_custody();

CREATE OR REPLACE FUNCTION public.guard_physical_request_line() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    who bigint := public.current_user_id();
    requester bigint;
    authority_code text;
    scope record;
BEGIN
    IF TG_OP='UPDATE' AND NEW.action IN ('pick','dispatch','handover','failed_delivery','return_transit','receive','reshelve',
        'extend','approve_extension','reject_extension','recall') THEN
        PERFORM public.guard_physical_loan_change(OLD,NEW);
        RETURN NEW;
    END IF;
    IF TG_OP='UPDATE' AND (OLD.dispatched_at IS NOT NULL OR (OLD.state='preparing' AND NEW.action NOT IN ('cancel','amend'))) THEN
        RAISE EXCEPTION 'Use the loan workflow' USING ERRCODE='23514';
    END IF;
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

CREATE OR REPLACE FUNCTION public.record_physical_request_line() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE requester bigint;
BEGIN
    SELECT requester_id INTO STRICT requester FROM public.physical_requests WHERE id=NEW.request_id;
    INSERT INTO public.event_history(entity_type,entity_id,operation,actor_type,actor_user_id,source,request_id,
        correlation_id,after_state)
    SELECT 'aggregation',NEW.aggregation_id,'PHYSICAL_REQUEST_'||upper(NEW.action),'user',public.current_user_id(),
        coalesce(nullif(current_setting('app.event_source',true),''),'api'),
        nullif(current_setting('app.request_id',true),'')::uuid,nullif(current_setting('app.correlation_id',true),'')::uuid,
        to_jsonb(NEW)-'reason'-'unit_id'||jsonb_build_object('physical_request_line_id',NEW.id,
            'requester_id',requester,'request_reason',NEW.reason)
        || coalesce((SELECT jsonb_build_object('custodian_id',cs.custodian_id,'taken_to',cs.taken_to,
            'last_space_id',cs.last_space_id,'current_site_id',sp.site_id) FROM public.physical_custody cs
            LEFT JOIN public.spaces sp ON sp.id=cs.last_space_id WHERE cs.line_id=NEW.id),'{}'::jsonb);
    IF NEW.action IN ('dispatch','approve_extension','receive') THEN PERFORM public.refresh_physical_loan_alarms(NEW); END IF;
    IF NEW.action IN ('pick','dispatch','handover','failed_delivery','return_transit','receive','reshelve','extend','approve_extension','reject_extension','recall') THEN
        PERFORM public.notify_physical_loan(NEW.id,NEW.action);
        RETURN NEW;
    END IF;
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

CREATE OR REPLACE FUNCTION public.physical_request_line_visible(p_user bigint,p_line bigint)
RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT EXISTS (SELECT FROM public.physical_request_lines l JOIN public.physical_requests h ON h.id=l.request_id
      WHERE l.id=p_line AND public.user_can_view_aggregation(p_user,l.aggregation_id) AND
        (p_user IN (h.requester_id,l.recipient_id) OR public.physical_request_staff(p_user,l.site_id,'physical_requests.manage')
         OR public.physical_request_staff(p_user,l.site_id,'physical_requests.view_all')
         OR (l.state IN ('approved','preparing','in_transit','on_loan','return_in_transit','received','reshelved')
              AND public.physical_loan_worker(p_user,l.site_id,l.aggregation_id))
         OR (l.referred AND public.physical_request_staff(p_user,l.site_id,'physical_requests.approve'))))
$$;

CREATE OR REPLACE FUNCTION public.protect_scan_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE key uuid;
BEGIN
    IF TG_TABLE_NAME='physical_scan_sessions' THEN
        IF OLD.step IN ('done','cancelled') THEN
            RAISE EXCEPTION 'The scan session is closed' USING ERRCODE='23514';
        END IF;
        IF TG_OP='UPDATE' AND NEW.step='done' AND (NEW.completed_at IS NULL OR NEW.confirmation_key IS NULL
            OR NEW.confirmation_digest IS NULL OR (NEW.action<>'reprint' AND NEW.badge_label IS NULL)
            OR current_setting('app.physical_scan_session',true) IS DISTINCT FROM NEW.id::text) THEN
            RAISE EXCEPTION 'Confirm the reviewed scan session' USING ERRCODE='23514';
        END IF;
    ELSE
        key:=CASE WHEN TG_OP='DELETE' THEN OLD.session_id ELSE NEW.session_id END;
        IF TG_OP='DELETE' AND OLD.kind='aggregation' AND EXISTS (SELECT FROM public.disposition_retained_records
            WHERE resource_kind='aggregation' AND resource_id=OLD.entity_id) THEN RETURN OLD; END IF;
        IF TG_OP='DELETE' AND OLD.request_line_id IS NOT NULL AND EXISTS (
            SELECT FROM public.physical_request_lines l JOIN public.disposition_retained_records r
              ON r.resource_kind='aggregation' AND r.resource_id IN (l.aggregation_id,l.unit_id)
            WHERE l.id=OLD.request_line_id) THEN RETURN OLD; END IF;
        IF EXISTS (SELECT FROM public.physical_scan_sessions WHERE id=key AND step IN ('done','cancelled')) THEN
            RAISE EXCEPTION 'The scan session is closed' USING ERRCODE='23514';
        END IF;
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END $$;

INSERT INTO public.schema_migrations(version) VALUES ('141_physical_requests') ON CONFLICT DO NOTHING;
INSERT INTO public.schema_migrations(version) VALUES ('142_physical_loans');
COMMIT;
