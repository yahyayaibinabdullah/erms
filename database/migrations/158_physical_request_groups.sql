BEGIN;

CREATE OR REPLACE FUNCTION public.physical_request_approvers(p_site bigint, p_item bigint, p_requester bigint)
RETURNS TABLE(id bigint, role_id bigint) LANGUAGE sql STABLE AS $$
    WITH candidates AS MATERIALIZED (
        SELECT a.user_id AS id,min(a.role_id) AS role_id
        FROM public.space_site_grants g
        JOIN public.user_role_assignments a USING (role_id)
        JOIN public.users u ON u.id=a.user_id
        WHERE g.site_id=p_site AND g.permission_code='physical_requests.approve'
          AND u.id<>p_requester AND u.status='active' AND u.account_type='person'
          AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
          AND public.role_effectively_active(a.role_id)
        GROUP BY a.user_id
    ), members AS MATERIALIZED (
        SELECT p.id,p.role_id,array_agg(DISTINCT a.role_id ORDER BY a.role_id) AS roles
        FROM candidates p JOIN public.user_role_assignments a ON a.user_id=p.id
        WHERE a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
        GROUP BY p.id,p.role_id
    ), groups AS MATERIALIZED (
        SELECT roles,min(id) AS member FROM members GROUP BY roles
    ), permitted AS MATERIALIZED (
        SELECT roles FROM groups
        WHERE public.user_has_global_privilege(member,'physical_requests.approve')
          AND public.user_can_view_aggregation(member,p_item)
    )
    SELECT m.id,m.role_id FROM members m JOIN permitted USING(roles)
    WHERE nullif(current_setting('app.request_approver_ids',true),'') IS NULL
       OR m.id=ANY(nullif(current_setting('app.request_approver_ids',true),'')::bigint[])
$$;

CREATE OR REPLACE FUNCTION public.guard_physical_loan_change(prior public.physical_request_lines, next public.physical_request_lines)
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
    IF current_setting('app.physical_recipient',true)='yes' THEN
        -- Keep the worker and the approved terms. Only the recipient can give this evidence.
        allowed:=who=prior.recipient_id AND public.physical_request_line_visible(who,prior.id)
            AND public.user_can_view_aggregation(who,prior.unit_id)
            AND (to_jsonb(next)-ARRAY['state','version','action','updated_at','reason','handed_to_id',
                                      'next_action','requested_extension'])
                = (to_jsonb(prior)-ARRAY['state','version','action','updated_at','reason','handed_to_id',
                                         'next_action','requested_extension'])
            AND (next.action='handover' OR next.handed_to_id IS NOT DISTINCT FROM prior.handed_to_id)
            AND (next.action='extend' OR next.requested_extension IS NOT DISTINCT FROM prior.requested_extension)
            AND CASE next.action
                WHEN 'handover' THEN prior.state='in_transit' AND next.next_action IS NULL
                WHEN 'return_transit' THEN prior.state='on_loan' AND next.next_action IS NULL
                WHEN 'extend' THEN prior.state='on_loan' AND prior.requested_extension IS NULL
                    AND prior.recalled_at IS NULL AND next.next_action IS NOT DISTINCT FROM prior.next_action
                ELSE false END;
    ELSIF next.action IN ('recall','extend','approve_extension','reject_extension') THEN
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

CREATE OR REPLACE FUNCTION public.guard_loan_custody() RETURNS trigger LANGUAGE plpgsql AS $$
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
    IF current_setting('app.physical_recipient',true)='yes' THEN
        IF TG_OP='UPDATE' AND operation='handover' AND item.state='in_transit'
           AND current_setting('app.physical_loan_line',true)=key::text
           AND public.current_user_id()=item.recipient_id AND NEW.custodian_id=item.recipient_id
           AND public.physical_request_line_visible(item.recipient_id,item.id)
           AND public.user_can_view_aggregation(item.recipient_id,item.unit_id)
           AND OLD.received_at IS NULL AND to_jsonb(NEW)-'custodian_id'=to_jsonb(OLD)-'custodian_id' THEN
            RETURN NEW;
        END IF;
        RAISE EXCEPTION 'Invalid recipient custody change' USING ERRCODE='23514';
    END IF;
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

INSERT INTO public.schema_migrations(version) VALUES ('158_physical_request_groups');
COMMIT;
