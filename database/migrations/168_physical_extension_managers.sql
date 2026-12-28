-- Use current Site management authority for loan extensions.
-- Keep the original request referral and all previous decisions.
BEGIN;

CREATE OR REPLACE FUNCTION public.notify_physical_loan(p_line bigint,p_kind text,p_at timestamptz DEFAULT NULL)
RETURNS void LANGUAGE sql AS $$
    WITH line AS (SELECT l.*,h.requester_id FROM public.physical_request_lines l JOIN public.physical_requests h ON h.id=l.request_id
        WHERE l.id=p_line), people AS (
        SELECT unnest(ARRAY[l.requester_id,l.recipient_id,l.manager_id,l.approver_id,l.sender_id,l.handed_to_id,l.received_by_id,l.worker_id,c.custodian_id]) AS id
        FROM line l LEFT JOIN public.physical_custody c ON c.line_id=l.id WHERE p_kind NOT IN ('extend','escalation','review_required','ack_required','ack_reminder','ack_admin','ack_escalation','non_receipt')
        UNION SELECT recipient_id FROM line WHERE p_kind IN ('ack_required','ack_reminder')
        UNION SELECT unnest(ARRAY[sender_id,worker_id,manager_id]) FROM line WHERE p_kind='non_receipt'
        UNION SELECT manager_id FROM line WHERE p_kind='ack_admin'
        UNION SELECT a.user_id FROM line l JOIN public.space_site_grants g ON g.site_id=l.site_id
        JOIN public.user_role_assignments a ON a.role_id=g.role_id WHERE g.permission_code IN ('physical_requests.manage','spaces.administer')
            AND (p_kind<>'extend' OR g.permission_code='physical_requests.manage')
            AND p_kind NOT IN ('escalation','ack_required','ack_reminder','ack_escalation') AND public.physical_request_staff(a.user_id,l.site_id,g.permission_code)
        UNION SELECT a.user_id FROM line l JOIN public.roles r ON r.is_information_governance
        JOIN public.user_role_assignments a ON a.role_id=r.id WHERE p_kind IN ('escalation','non_receipt','ack_escalation') AND public.physical_escalation_manager(a.user_id,l.aggregation_id,l.site_id)
    ) INSERT INTO public.physical_request_notices(line_id,version,kind,user_id,actor_id,occurrence)
    SELECT l.id,l.version,p_kind,u.id,CASE WHEN p_kind IN ('advance','due','overdue','escalation','ack_reminder','ack_admin','ack_escalation') THEN NULL ELSE public.current_user_id() END,p_at
    FROM line l CROSS JOIN people JOIN public.users u ON u.id=people.id AND u.status='active' AND u.account_type='person'
    WHERE public.user_can_view_aggregation(u.id,l.aggregation_id)
      AND NOT (p_kind IN ('advance','due','overdue') AND u.id=l.recipient_id
               AND l.state IN ('awaiting_acknowledgement','delivery_disputed'))
    ON CONFLICT DO NOTHING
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
            AND (next.action='acknowledge' OR next.handed_to_id IS NOT DISTINCT FROM prior.handed_to_id)
            AND (next.action='extend' OR next.requested_extension IS NOT DISTINCT FROM prior.requested_extension)
            AND CASE next.action
                WHEN 'acknowledge' THEN prior.state IN ('in_transit','awaiting_acknowledgement') AND next.next_action IS NULL
                WHEN 'non_receipt' THEN prior.state IN ('in_transit','awaiting_acknowledgement') AND next.next_action IS NULL
                WHEN 'return_transit' THEN prior.state='on_loan' AND next.next_action IS NULL
                WHEN 'extend' THEN prior.state='on_loan' AND prior.requested_extension IS NULL
                    AND prior.recalled_at IS NULL AND next.next_action IS NOT DISTINCT FROM prior.next_action
                ELSE false END;
    ELSIF next.action IN ('acknowledge','non_receipt') THEN
        allowed:=false;
    ELSIF next.action IN ('resend_ack','redeliver') THEN
        allowed:=public.physical_request_staff(who,next.site_id,'physical_requests.manage')
            AND public.user_can_view_aggregation(who,prior.aggregation_id)
            AND public.user_can_view_aggregation(who,prior.unit_id)
            AND (to_jsonb(next)-ARRAY['state','version','action','updated_at','reason','next_action'])
              = (to_jsonb(prior)-ARRAY['state','version','action','updated_at','reason','next_action']);
    ELSIF next.action IN ('recall','extend','approve_extension','reject_extension') THEN
        allowed:=public.physical_request_staff(who,next.site_id,'physical_requests.manage')
               AND public.user_can_view_aggregation(who,next.aggregation_id);
    ELSE
        allowed:=public.physical_loan_worker(who,next.site_id,next.aggregation_id) AND public.physical_loan_worker(who,next.site_id,next.unit_id)
            AND next.worker_id=who;
    END IF;
    IF NOT coalesce(allowed,false) THEN RAISE EXCEPTION 'Loan authority required' USING ERRCODE='42501'; END IF;
    IF next.action IN ('dispatch','pick','handover','acknowledge','approve_extension') AND
        (NOT public.physical_request_people_allowed(requester,next.recipient_id,next.aggregation_id)
         OR NOT disposition_private.physical_item_remaining('aggregations',next.aggregation_id)
         OR NOT disposition_private.physical_item_remaining('aggregations',next.unit_id)
         OR NOT public.user_can_view_aggregation(next.recipient_id,next.unit_id)) THEN
        RAISE EXCEPTION 'Loan is unavailable' USING ERRCODE='23514';
    END IF;
    SELECT * INTO custody FROM public.physical_custody WHERE line_id=next.id;
    allowed:=CASE next.action
        WHEN 'pick' THEN prior.state='approved' AND next.state='preparing'
          AND EXISTS (SELECT FROM public.physical_location_ids(prior.unit_id) WHERE current_id>0)
          AND NOT EXISTS (SELECT FROM public.physical_custody WHERE aggregation_id=prior.unit_id AND received_at IS NULL)
        WHEN 'dispatch' THEN prior.state IN ('approved','preparing') AND next.state='in_transit' AND next.sender_id=who
          AND next.dispatched_at BETWEEN prior.starts_at AND prior.ends_at AND custody.received_at IS NULL
          AND custody.dispatched_at=next.dispatched_at AND custody.aggregation_id=next.unit_id
          AND EXISTS (SELECT FROM public.aggregations WHERE id=next.unit_id AND current_space_id=-3 AND current_box_id IS NULL)
        WHEN 'handover' THEN prior.state='in_transit' AND next.state='awaiting_acknowledgement'
          AND next.handed_to_id IS NULL AND next.next_action IS NULL AND custody.line_id=next.id
          AND custody.received_at IS NULL AND next.due_at=prior.due_at AND next.dispatched_at=prior.dispatched_at
          AND (to_jsonb(next)-ARRAY['state','version','action','updated_at','reason','worker_id','next_action','observed_at'])
            = (to_jsonb(prior)-ARRAY['state','version','action','updated_at','reason','worker_id','next_action','observed_at'])
        WHEN 'non_receipt' THEN next.state='delivery_disputed' AND custody.line_id=next.id AND custody.received_at IS NULL
        WHEN 'resend_ack' THEN prior.state='delivery_disputed' AND next.state='awaiting_acknowledgement' AND next.next_action IS NULL
        WHEN 'redeliver' THEN prior.state='delivery_disputed' AND next.state='in_transit' AND btrim(next.next_action)<>''
        WHEN 'acknowledge' THEN next.state='on_loan' AND next.handed_to_id=next.recipient_id
          AND custody.custodian_id=next.recipient_id
        WHEN 'failed_delivery' THEN prior.state='in_transit' AND next.state=prior.state AND btrim(next.next_action)<>''
        WHEN 'return_transit' THEN prior.state IN ('in_transit','on_loan') AND next.state='return_in_transit'
        WHEN 'receive' THEN prior.state IN ('on_loan','in_transit','return_in_transit') AND next.state='received'
          AND next.received_by_id=who AND btrim(next.condition_on_return)<>''
        WHEN 'reshelve' THEN prior.state='received' AND next.state='reshelved' AND custody.received_at IS NOT NULL
          AND EXISTS (SELECT FROM public.physical_location_ids(next.unit_id) WHERE current_id=assigned_id AND current_id>0)
        WHEN 'recall' THEN prior.state='on_loan' AND next.state=prior.state
          AND prior.recalled_at IS NULL AND next.recalled_at IS NOT NULL
          AND prior.requested_extension IS NULL AND next.requested_extension IS NULL
          AND next.due_at IS NOT DISTINCT FROM prior.due_at
        WHEN 'extend' THEN prior.state IN ('in_transit','on_loan') AND next.state=prior.state
          AND prior.recalled_at IS NULL AND prior.requested_extension IS NULL AND next.requested_extension>prior.due_at
        WHEN 'reject_extension' THEN prior.state IN ('in_transit','on_loan') AND next.state=prior.state
          AND prior.requested_extension IS NOT NULL AND next.requested_extension IS NULL
          AND next.due_at IS NOT DISTINCT FROM prior.due_at
        WHEN 'approve_extension' THEN prior.state IN ('in_transit','on_loan') AND next.state=prior.state
          AND next.due_at=prior.requested_extension AND next.requested_extension IS NULL
          AND (who<>requester OR public.user_has_governance_clearance(who,(SELECT security_level_id FROM public.aggregations WHERE id=next.aggregation_id)))
        ELSE false END;
    IF NOT coalesce(allowed,false) THEN RAISE EXCEPTION 'Invalid loan transition' USING ERRCODE='23514'; END IF;
END $$;

INSERT INTO public.schema_migrations(version) VALUES ('168_physical_extension_managers');

COMMIT;
