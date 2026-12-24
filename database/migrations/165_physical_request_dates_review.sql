BEGIN;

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
        IF TG_OP='INSERT' AND NEW.action='submit' AND NEW.version=1 AND NEW.state='submitted' THEN
            IF NEW.starts_at>=NEW.ends_at OR NEW.ends_at<clock_timestamp() THEN
                RAISE EXCEPTION 'Invalid delivery window at submission'
                    USING ERRCODE='23514', CONSTRAINT='physical_request_submit_window';
            END IF;
            RETURN NEW;
        END IF;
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
    -- Keep both events. Send the notice with the proposal in the same transaction.
    IF NEW.action='request_dates' AND current_setting('app.physical_request_direct_proposal',true)='on' THEN
        RETURN NEW;
    END IF;
    IF NEW.action IN ('dispatch','approve_extension','receive') THEN PERFORM public.refresh_physical_loan_alarms(NEW); END IF;
    IF NEW.action IN ('pick','dispatch','handover','failed_delivery','return_transit','receive','reshelve','extend','approve_extension','reject_extension','recall') THEN
        PERFORM public.notify_physical_loan(NEW.id,NEW.action);
        RETURN NEW;
    END IF;
    INSERT INTO public.physical_request_notices(line_id,version,kind,user_id,actor_id)
    WITH people AS (
        SELECT unnest(ARRAY[requester,NEW.recipient_id,NEW.manager_id,NEW.worker_id,NEW.approver_id]) AS id
        UNION SELECT a.user_id FROM public.space_site_grants g JOIN public.user_role_assignments a ON a.role_id=g.role_id
        WHERE g.site_id=NEW.site_id AND g.permission_code='physical_requests.manage'
          AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
          AND public.role_effectively_active(g.role_id) AND public.user_has_global_privilege(a.user_id,g.permission_code)
        UNION SELECT p.id FROM jsonb_to_recordset(NEW.referral->'people') AS p(id bigint)
        WHERE NEW.action IN ('refer','approve','reject','cancel')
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

INSERT INTO public.schema_migrations(version) VALUES ('165_physical_request_dates_review');
COMMIT;
