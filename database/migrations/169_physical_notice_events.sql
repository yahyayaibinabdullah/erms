-- Keep sent references and pending delivery groups. Capture new actions as events.
BEGIN;
SET LOCAL lock_timeout = '5s';
-- Save one event per action, request, Site and type. The delivery key spans Sites.
CREATE TABLE public.physical_notice_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    request_id bigint NOT NULL REFERENCES public.physical_requests(id) ON DELETE CASCADE,
    site_id bigint NOT NULL REFERENCES public.space_sites(id),
    kind text NOT NULL,
    actor_id bigint REFERENCES public.users(id),
    occurrence timestamptz,
    batch text NOT NULL,
    transaction_id xid8 NOT NULL DEFAULT pg_current_xact_id(),
    UNIQUE (request_id,kind,batch,site_id,transaction_id)
);

-- Record the authority of each possible participant once. Do not make item copies here.
CREATE TABLE public.physical_notice_authority (
    event_id bigint NOT NULL REFERENCES public.physical_notice_events(id) ON DELETE CASCADE,
    person bigint NOT NULL,
    roles bigint[] NOT NULL,
    units bigint[] NOT NULL,
    clearance integer NOT NULL,
    governance integer,
    escalation integer,
    staff boolean NOT NULL,
    PRIMARY KEY (event_id,person)
);

-- Store only identifiers and access facts. The worker checks them before it makes references.
CREATE TABLE public.physical_notice_items (
    event_id bigint NOT NULL REFERENCES public.physical_notice_events(id) ON DELETE CASCADE,
    line_id bigint NOT NULL REFERENCES public.physical_request_lines(id) ON DELETE CASCADE,
    version integer NOT NULL,
    participants bigint[] NOT NULL,
    direct_only boolean NOT NULL,
    omit bigint,
    required_level integer NOT NULL,
    type_roles bigint[],
    view_roles bigint[],
    member_unit bigint,
    PRIMARY KEY (event_id,line_id,version)
);
CREATE INDEX physical_notice_item_line ON public.physical_notice_items(line_id,event_id);

CREATE FUNCTION public.capture_physical_authority(e public.physical_notice_events, people bigint[], first_site boolean)
RETURNS void LANGUAGE sql AS $$
    WITH candidates AS MATERIALIZED (
        SELECT unnest(people) AS id
        UNION
        SELECT a.user_id FROM public.space_site_grants g JOIN public.user_role_assignments a USING(role_id)
        WHERE first_site AND g.site_id=e.site_id AND e.kind NOT IN ('ack_required','ack_reminder')
          AND (g.permission_code='physical_requests.manage'
            OR (e.kind NOT IN ('submitted','conflict','referred','decision','changed','extend')
                AND g.permission_code='spaces.administer')
            OR (e.kind IN ('escalation','ack_escalation','non_receipt')
                AND g.permission_code IN ('physical_requests.approve','physical_requests.view_all')))
    ), members AS MATERIALIZED (
        SELECT u.id,array_agg(DISTINCT a.role_id ORDER BY a.role_id) AS roles
        FROM candidates p JOIN public.users u USING(id) JOIN public.user_role_assignments a ON a.user_id=u.id
        WHERE u.status='active' AND u.account_type='person'
          AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
          AND NOT EXISTS (SELECT FROM public.physical_notice_authority old WHERE old.event_id=e.id AND old.person=u.id)
        GROUP BY u.id
    ), sets AS MATERIALIZED (
        SELECT roles,min(id) AS member FROM members GROUP BY roles
    ), rights AS MATERIALIZED (
        SELECT s.roles,array_agg(r.id) AS active_roles,array_agg(r.org_unit_id) AS units,
            max(level.level_number) AS clearance,
            max(level.level_number) FILTER (WHERE r.is_information_governance) AS governance,
            max(level.level_number) FILTER (WHERE r.is_information_governance AND p.code='INFO_GOV_MGR') AS escalation,
            public.physical_request_staff(s.member,e.site_id,'physical_requests.manage') AS manager,
            public.physical_request_staff(s.member,e.site_id,'spaces.administer') AS administrator,
            CASE WHEN e.kind IN ('escalation','ack_escalation','non_receipt') THEN
                public.physical_request_staff(s.member,e.site_id,'physical_requests.approve')
                OR public.physical_request_staff(s.member,e.site_id,'physical_requests.view_all') END AS other_staff
        FROM sets s JOIN public.roles r ON r.id=ANY(s.roles)
        JOIN public.security_levels level ON level.id=r.security_level_id
        JOIN public.profiles p ON p.id=r.profile_id
        WHERE public.role_effectively_active(r.id) AND public.user_has_global_privilege(s.member,'aggregation.view')
        GROUP BY s.roles,s.member
    )
    INSERT INTO public.physical_notice_authority
    SELECT e.id,m.id,r.active_roles,r.units,r.clearance,r.governance,
        CASE WHEN e.kind IN ('escalation','ack_escalation','non_receipt')
            AND (r.manager OR r.administrator OR r.other_staff) THEN r.escalation END,
        CASE WHEN e.kind IN ('escalation','ack_escalation','ack_required','ack_reminder') THEN false
             WHEN e.kind IN ('submitted','conflict','referred','decision','changed','extend') THEN r.manager
             ELSE r.manager OR r.administrator END
    FROM members m JOIN rights r USING(roles)
$$;

-- Follow the same source as user_has_aggregation_permission. Use the owner of the target.
-- A null role list permits all active roles. An empty list permits none.
CREATE FUNCTION public.capture_physical_notice(p_line bigint,p_kind text,p_at timestamptz DEFAULT NULL,
                                              related_people bigint[] DEFAULT NULL)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    l public.physical_request_lines; e public.physical_notice_events;
    requester bigint; custodian bigint; actor bigint; people bigint[]; omitted bigint;
    batch_id text; initial boolean;
BEGIN
    SELECT * INTO STRICT l FROM public.physical_request_lines WHERE id=p_line;
    SELECT requester_id INTO STRICT requester FROM public.physical_requests WHERE id=l.request_id;
    actor:=public.current_user_id();
    IF p_kind IN ('advance','due','overdue','escalation','ack_reminder','ack_admin','ack_escalation') THEN
        actor:=NULL;
        batch_id:='alarm/'||extract(epoch FROM p_at)::text;
    ELSIF p_kind='review_required' THEN
        batch_id:='review';
    ELSE
        batch_id:=concat_ws('/',pg_current_xact_id(),nullif(current_setting('app.correlation_id',true),''),
            actor,CASE WHEN p_kind IN ('changed','decision') THEN l.action END);
    END IF;
    IF related_people IS NOT NULL THEN
        people:=related_people;
    ELSIF p_kind IN ('submitted','conflict','referred','decision','changed') THEN
        people:=ARRAY[requester,l.recipient_id,l.manager_id,l.worker_id,l.approver_id];
        IF l.action IN ('refer','approve','reject','cancel') THEN
            people:=people||ARRAY(SELECT p.id FROM jsonb_to_recordset(l.referral->'people') AS p(id bigint));
        END IF;
    ELSIF p_kind IN ('ack_required','ack_reminder') THEN
        people:=ARRAY[l.recipient_id];
    ELSIF p_kind='ack_admin' THEN
        people:=ARRAY[l.manager_id];
    ELSIF p_kind='non_receipt' THEN
        people:=ARRAY[l.sender_id,l.worker_id,l.manager_id];
    ELSIF p_kind IN ('extend','escalation','ack_escalation','review_required') THEN
        people:='{}';
    ELSE
        SELECT custodian_id INTO custodian FROM public.physical_custody WHERE line_id=p_line;
        people:=ARRAY[requester,l.recipient_id,l.manager_id,l.approver_id,l.sender_id,
                      l.handed_to_id,l.received_by_id,l.worker_id,custodian];
    END IF;
    IF p_kind IN ('advance','due','overdue') AND l.state IN ('awaiting_acknowledgement','delivery_disputed') THEN
        omitted:=l.recipient_id;
    ELSIF actor IS NOT NULL AND p_kind NOT IN ('conflict','ack_required','ack_reminder','ack_admin',
            'ack_escalation','non_receipt','review_required','advance','due','overdue','escalation')
        AND NOT (p_kind='referred' AND l.state='awaiting_approval' AND coalesce(l.referral->'people'
            @> jsonb_build_array(jsonb_build_object('id',actor)),false))
        AND NOT (p_kind='recall' AND actor=l.recipient_id AND l.received_at IS NULL)
        AND NOT (p_kind='changed' AND l.action='propose' AND actor IN (requester,l.recipient_id)) THEN
        omitted:=actor;
    END IF;
    people:=array_remove(array_remove(people,NULL),omitted);
    SELECT * INTO e FROM public.physical_notice_events
    WHERE request_id=l.request_id AND kind=p_kind AND batch=batch_id AND site_id=l.site_id
      AND transaction_id=pg_current_xact_id();
    initial:=NOT FOUND;
    IF initial THEN
        INSERT INTO public.physical_notice_events(request_id,site_id,kind,actor_id,occurrence,batch)
        VALUES(l.request_id,l.site_id,p_kind,actor,p_at,batch_id) RETURNING * INTO e;
    END IF;
    IF initial OR EXISTS (SELECT FROM unnest(people) u(id) WHERE NOT EXISTS (
        SELECT FROM public.physical_notice_authority a WHERE a.event_id=e.id AND a.person=u.id)) THEN
        PERFORM public.capture_physical_authority(e,people,initial);
    END IF;

    WITH RECURSIVE source AS (
        SELECT id,parent_aggregation_id,inherit_acl_from_parent,false AS child_default
        FROM public.aggregations WHERE id=l.aggregation_id
        UNION ALL
        SELECT a.id,a.parent_aggregation_id,a.inherit_acl_from_parent,a.default_child_aggregation_acl_mode='custom'
        FROM source s JOIN public.aggregations a ON a.id=s.parent_aggregation_id
        WHERE s.inherit_acl_from_parent AND NOT s.child_default
    ), target AS MATERIALIZED (
        SELECT * FROM source WHERE child_default OR NOT inherit_acl_from_parent OR parent_aggregation_id IS NULL
    ), grants AS MATERIALIZED (
        SELECT g.role_id,g.principal_type FROM target s JOIN public.aggregation_acl_grants g ON g.aggregation_id=s.id
        JOIN public.permissions p ON p.id=g.permission_id WHERE NOT s.child_default AND p.code='aggregation.view'
        UNION ALL
        SELECT g.role_id,g.principal_type FROM target s JOIN public.aggregation_child_aggregation_acl_defaults g ON g.aggregation_id=s.id
        JOIN public.permissions p ON p.id=g.permission_id WHERE s.child_default AND p.code='aggregation.view'
    )
    INSERT INTO public.physical_notice_items
    SELECT e.id,l.id,l.version,people,related_people IS NOT NULL,omitted,required.level_number,
        CASE WHEN a.type_id IS NOT NULL AND NOT EXISTS (SELECT FROM public.resource_type_role_grants g
              WHERE g.kind='aggregation' AND g.type_id=a.type_id AND g.role_id IS NULL)
             THEN ARRAY(SELECT g.role_id FROM public.resource_type_role_grants g
              WHERE g.kind='aggregation' AND g.type_id=a.type_id) END,
        CASE WHEN NOT EXISTS (SELECT FROM grants WHERE principal_type='everyone') THEN ARRAY(
              SELECT role_id FROM grants WHERE principal_type='role'
              UNION SELECT r.role_id FROM grants g CROSS JOIN LATERAL
                public.contextual_acl_roles(a.owning_org_unit_id,g.principal_type) r
                WHERE g.principal_type IN ('owning_and_higher_level_unit_managers','effective_file_administrator')) END,
        CASE WHEN EXISTS (SELECT FROM grants WHERE principal_type='org_unit_members') THEN a.owning_org_unit_id END
    FROM public.aggregations a JOIN public.security_levels required ON required.id=a.security_level_id
    WHERE a.id=l.aggregation_id AND a.disposition_status<>10
    ON CONFLICT (event_id,line_id,version) DO UPDATE SET
        participants=physical_notice_items.participants||excluded.participants,
        direct_only=physical_notice_items.direct_only AND excluded.direct_only;
END $$;

CREATE OR REPLACE FUNCTION public.set_physical_notice_batch() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE parent bigint; operation text; batch text;
BEGIN
    IF NEW.batch_key IS NOT NULL THEN RETURN NEW; END IF;
    SELECT request_id,action INTO STRICT parent,operation
    FROM public.physical_request_lines WHERE id=NEW.line_id;
    -- Keep the review event. Only the final decision needs a message.
    IF NEW.kind='changed' AND operation='review'
       AND current_setting('app.combined_request_review',true)='on' THEN
        RETURN NULL;
    END IF;
    IF NEW.kind IN ('advance','due','overdue','escalation','ack_reminder','ack_admin','ack_escalation') THEN
        batch:='alarm/'||extract(epoch FROM NEW.occurrence)::text;
    ELSIF NEW.kind='review_required' THEN
        batch:='review';
    ELSE
        batch:=concat_ws('/',pg_current_xact_id(),nullif(current_setting('app.correlation_id',true),''),
            NEW.actor_id,CASE WHEN NEW.kind IN ('changed','decision') THEN operation END);
    END IF;
    NEW.batch_key:=concat_ws('/',parent,NEW.user_id,NEW.kind,batch);
    RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION public.notify_physical_loan(p_line bigint,p_kind text,p_at timestamptz DEFAULT NULL)
RETURNS void LANGUAGE sql AS $$
    SELECT public.capture_physical_notice(p_line,p_kind,p_at)
$$;

CREATE OR REPLACE FUNCTION public.record_physical_request_line() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE requester bigint; other record;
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
    IF NEW.action IN ('handover','resend_ack','non_receipt','redeliver','acknowledge') THEN
        DELETE FROM public.physical_loan_alarms WHERE line_id=NEW.id AND kind IN ('ack_reminder','ack_admin','ack_escalation');
        DELETE FROM public.physical_notice_items i USING public.physical_notice_events e
        WHERE i.event_id=e.id AND i.line_id=NEW.id AND e.kind IN ('ack_required','ack_reminder','ack_admin','ack_escalation');
        DELETE FROM public.physical_request_notices WHERE line_id=NEW.id AND sent_at IS NULL
            AND kind IN ('ack_required','ack_reminder','ack_admin','ack_escalation');
        IF NEW.action IN ('handover','resend_ack') THEN
            PERFORM public.schedule_physical_acknowledgement(NEW);
        END IF;
        IF NEW.state IN ('awaiting_acknowledgement','delivery_disputed') THEN
            UPDATE public.physical_notice_items i SET omit=NEW.recipient_id FROM public.physical_notice_events e
            WHERE i.event_id=e.id AND i.line_id=NEW.id AND e.kind IN ('advance','due','overdue');
            DELETE FROM public.physical_request_notices WHERE line_id=NEW.id AND sent_at IS NULL
                AND user_id=NEW.recipient_id AND kind IN ('advance','due','overdue');
        END IF;
        PERFORM public.notify_physical_loan(NEW.id,CASE
            WHEN NEW.action IN ('handover','resend_ack') THEN 'ack_required'
            WHEN NEW.action='acknowledge' THEN 'handover' ELSE NEW.action END);
        RETURN NEW;
    END IF;
    IF NEW.action IN ('pick','dispatch','failed_delivery','return_transit','receive','reshelve','extend','approve_extension','reject_extension','recall') THEN
        PERFORM public.notify_physical_loan(NEW.id,NEW.action);
        RETURN NEW;
    END IF;
    IF NEW.action='review' AND current_setting('app.combined_request_review',true)='on' THEN RETURN NEW; END IF;
    PERFORM public.capture_physical_notice(NEW.id,CASE WHEN NEW.action='submit' THEN 'submitted'
        WHEN NEW.action='refer' THEN 'referred' WHEN NEW.action IN ('approve','reject','cancel') THEN 'decision'
        ELSE 'changed' END);
    IF NEW.action IN ('submit','queue','amend','propose','accept') THEN
        FOR other IN
            SELECT l.id,h.requester_id,l.recipient_id FROM public.physical_request_lines l
            JOIN public.physical_requests h ON h.id=l.request_id
            WHERE l.unit_id=NEW.unit_id AND l.id<>NEW.id AND l.state NOT IN ('cancelled','rejected')
              AND l.starts_at<coalesce(NEW.proposed_return,NEW.return_at)
              AND coalesce(l.allocation_end,l.return_at)>coalesce(NEW.proposed_start,NEW.starts_at)
        LOOP
            IF NEW.action<>'accept' THEN PERFORM public.capture_physical_notice(NEW.id,'conflict'); END IF;
            IF NEW.action IN ('submit','propose','accept','amend') THEN
                -- Give participants the reference to their own request only once.
                PERFORM public.capture_physical_notice(other.id,'conflict',NULL,ARRAY(
                    SELECT DISTINCT id FROM unnest(ARRAY[other.requester_id,other.recipient_id]) p(id)
                    WHERE NEW.action='accept' OR NOT (
                       (id=ANY(array_remove(ARRAY[requester,NEW.recipient_id,NEW.manager_id,NEW.worker_id,NEW.approver_id],NULL))
                        OR public.physical_request_staff(id,NEW.site_id,'physical_requests.manage'))
                       AND public.user_can_view_aggregation(id,NEW.aggregation_id))));
            END IF;
        END LOOP;
    END IF;
    RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION public.refresh_physical_loan_alarms(line public.physical_request_lines) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM public.physical_loan_alarms WHERE line_id=line.id;
    DELETE FROM public.physical_notice_items i USING public.physical_notice_events e
    WHERE i.event_id=e.id AND i.line_id=line.id AND e.kind IN ('advance','due','overdue','escalation');
    DELETE FROM public.physical_request_notices WHERE line_id=line.id AND sent_at IS NULL AND kind IN ('advance','due','overdue','escalation');
    IF line.received_at IS NULL THEN
        INSERT INTO public.physical_loan_alarms SELECT line.id,CASE WHEN n=0 THEN 'due' ELSE 'advance' END,
            line.due_at-n*interval '24 hours' FROM unnest(line.reminder_days) n
            WHERE line.due_at-n*interval '24 hours'>=line.updated_at ON CONFLICT DO NOTHING;
        INSERT INTO public.physical_loan_alarms VALUES(line.id,'overdue',line.due_at+line.overdue_days*interval '24 hours'),
            (line.id,'escalation',line.due_at+line.escalation_days*interval '24 hours');
    END IF;
END $$;

INSERT INTO public.schema_migrations(version) VALUES ('169_physical_notice_events');
COMMIT;
