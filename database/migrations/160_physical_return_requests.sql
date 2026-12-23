BEGIN;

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
               AND public.user_can_view_aggregation(who,next.aggregation_id)
               AND (next.action NOT IN ('approve_extension','reject_extension') OR NOT prior.referred
                    OR prior.referral IS NULL OR prior.referral->'people' @> jsonb_build_array(jsonb_build_object('id',who)));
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

INSERT INTO public.schema_migrations(version) VALUES ('160_physical_return_requests');
COMMIT;
