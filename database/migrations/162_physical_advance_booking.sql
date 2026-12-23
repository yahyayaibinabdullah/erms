BEGIN;

-- Only a loan with active custody can permit approval before reshelving.
CREATE FUNCTION public.physical_request_outstanding(p_unit bigint,p_current bigint,p_start timestamptz)
RETURNS TABLE(line_id bigint,can_book boolean) LANGUAGE sql STABLE AS $$
    SELECT l.id, l.state IN ('on_loan','return_in_transit')
        AND p_start>statement_timestamp() AND p_start>=l.allocation_end
    FROM public.physical_request_lines l
    JOIN public.physical_custody c ON c.line_id=l.id AND c.aggregation_id=l.unit_id AND c.received_at IS NULL
    WHERE p_current=-3 AND l.unit_id=p_unit
      AND l.state IN ('in_transit','on_loan','return_in_transit','received')
$$;

CREATE OR REPLACE FUNCTION public.guard_physical_request_line() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    who bigint := public.current_user_id();
    requester bigint;
    authority_code text;
    scope record;
    people jsonb;
BEGIN
    IF NEW.action IS DISTINCT FROM 'refer' AND TG_OP<>'DELETE' THEN
        IF TG_OP='INSERT' OR NEW.action IN ('amend','request_dates') THEN
            NEW.referral:=NULL;
            NEW.referred_to_id:=NULL;
        ELSE
            NEW.referral:=OLD.referral;
            NEW.referred_to_id:=OLD.referred_to_id;
        END IF;
    END IF;
    IF TG_OP='UPDATE' AND NEW.action IN ('approve','reject','cancel') THEN
        NEW.decision_by_id:=who;
    ELSIF TG_OP='UPDATE' THEN
        NEW.decision_by_id:=CASE WHEN NEW.action NOT IN ('amend','request_dates') THEN OLD.decision_by_id END;
    ELSIF TG_OP='INSERT' THEN
        NEW.decision_by_id:=NULL;
    END IF;
    IF TG_OP='UPDATE' AND NEW.action IN ('pick','dispatch','handover','failed_delivery','return_transit','receive','reshelve',
        'extend','approve_extension','reject_extension','recall') THEN
        PERFORM public.guard_physical_loan_change(OLD,NEW);
        RETURN NEW;
    END IF;
    IF TG_OP='UPDATE' AND (OLD.dispatched_at IS NOT NULL OR (OLD.state='preparing' AND NEW.action NOT IN ('cancel','amend','request_dates'))) THEN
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
        ELSIF NEW.action='request_dates' THEN
            IF NOT coalesce(public.physical_loan_worker(who,OLD.site_id,OLD.aggregation_id)
                     AND public.physical_loan_worker(who,OLD.site_id,OLD.unit_id),false) THEN
                RAISE EXCEPTION 'Worker authority required' USING ERRCODE='42501';
            END IF;
            -- Only the reviewer can send these dates to the requester.
            IF NEW.proposed_start IS NULL OR NEW.proposed_start<=clock_timestamp()
               OR NEW.proposed_end<=NEW.proposed_start
               OR NEW.worker_id IS DISTINCT FROM who OR NEW.self_approval OR NEW.approver_id IS NOT NULL
               OR (to_jsonb(NEW)-ARRAY['state','version','action','reason','updated_at','worker_id','proposed_start',
                   'proposed_end','proposed_return','approver_id','self_approval','approved_deadline','approved_days',
                   'allocation_end','decision_by_id','referral','referred_to_id'])
                 IS DISTINCT FROM
                  (to_jsonb(OLD)-ARRAY['state','version','action','reason','updated_at','worker_id','proposed_start',
                   'proposed_end','proposed_return','approver_id','self_approval','approved_deadline','approved_days',
                   'allocation_end','decision_by_id','referral','referred_to_id']) THEN
                RAISE EXCEPTION 'Invalid date request' USING ERRCODE='23514';
            END IF;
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
        IF NEW.action='refer' THEN
            SELECT jsonb_agg(jsonb_build_object('id',p.id,'role_id',p.role_id,
                        'name',u.name,'role',r.name) ORDER BY u.name,u.id)
            INTO people FROM public.physical_request_approvers(NEW.site_id,NEW.aggregation_id,requester) p
            JOIN public.users u ON u.id=p.id JOIN public.roles r ON r.id=p.role_id
            WHERE NEW.referred_to_id IS NULL OR p.id=NEW.referred_to_id;
            IF people IS NULL OR NEW.proposed_start IS NOT NULL OR NOT NEW.referred
               OR NEW.manager_id IS DISTINCT FROM who THEN
                RAISE EXCEPTION 'No eligible approval destination' USING ERRCODE='23514';
            END IF;
            NEW.referral:=jsonb_build_object('by_id',who,'at',NEW.updated_at,'reason',NEW.reason,
                'people',people,'version',NEW.version);
        ELSIF NEW.action IN ('approve','reject') AND OLD.state='awaiting_approval'
           AND OLD.referral IS NOT NULL AND NOT (OLD.referral->'people' @> jsonb_build_array(jsonb_build_object('id',who))) THEN
            RAISE EXCEPTION 'Referral assignment required' USING ERRCODE='42501';
        END IF;
        -- Cancellation and rejection do not load the location record.
        IF NEW.action='approve' THEN
            IF coalesce(scope.current_id,0)<1 AND NOT EXISTS (
                SELECT FROM public.physical_request_outstanding(scope.unit_id,scope.current_id,NEW.starts_at)
                WHERE can_book
            ) THEN
                RAISE EXCEPTION 'Item unavailable for approval' USING ERRCODE='23514';
            END IF;
            IF (NEW.approver_id<>who
                OR NEW.self_approval IS DISTINCT FROM (who=requester)
                OR (who=requester AND NOT EXISTS (SELECT FROM public.aggregations a WHERE a.id=NEW.aggregation_id
                     AND public.user_has_governance_clearance(who,a.security_level_id)))) THEN
                RAISE EXCEPTION 'Invalid physical request approval' USING ERRCODE='23514';
            END IF;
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
              WHEN 'request_dates' THEN OLD.state IN ('approved','preparing') AND NEW.state='under_review'
              WHEN 'queue' THEN OLD.action<>'request_dates' AND OLD.state='under_review' AND NEW.state='under_review'
              WHEN 'propose' THEN OLD.state='under_review' AND NEW.state='under_review'
              WHEN 'accept' THEN OLD.action<>'request_dates' AND OLD.proposed_start IS NOT NULL AND NEW.state='under_review'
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
          AND EXISTS (SELECT FROM public.physical_location_ids(prior.unit_id) WHERE current_id>0)
          AND NOT EXISTS (SELECT FROM public.physical_custody WHERE aggregation_id=prior.unit_id AND received_at IS NULL)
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

INSERT INTO public.schema_migrations(version) VALUES ('162_physical_advance_booking');
COMMIT;
