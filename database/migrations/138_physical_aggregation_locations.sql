BEGIN;
LOCK TABLE public.aggregations IN ACCESS EXCLUSIVE MODE;
-- Use this table only for an installation with old location text.
-- Keep the review report with the approved mappings. Each row covers one explicit value.
CREATE TABLE IF NOT EXISTS public.physical_location_upgrade_map (
    aggregation_id bigint NOT NULL,
    field_name text NOT NULL CHECK (field_name IN ('current_location','assigned_location')),
    original_value text NOT NULL,
    space_id bigint,
    box_id bigint,
    review_note text NOT NULL CHECK (btrim(review_note)<>''),
    reviewed_by bigint NOT NULL REFERENCES public.users(id),
    PRIMARY KEY (aggregation_id,field_name)
);

DO $$
BEGIN
 IF EXISTS(SELECT FROM public.aggregations a CROSS JOIN LATERAL (VALUES
    ('current_location',a.current_location),('assigned_location',a.assigned_location)) f(k,v)
    LEFT JOIN public.physical_location_upgrade_map m ON m.aggregation_id=a.id AND m.field_name=f.k
    WHERE f.v IS NOT NULL AND (m.original_value IS DISTINCT FROM f.v OR
         (a.medium='digital' AND m.space_id IS NOT NULL) OR (a.medium<>'digital' AND m.space_id IS NULL)
         OR m.space_id=-3 OR (m.box_id IS NOT NULL AND m.space_id IS NULL))) THEN
    RAISE EXCEPTION 'Review every existing location before upgrade. See physical_location_reviewed_mapping.sql';
 END IF;
END $$;
ALTER TABLE public.aggregations ADD COLUMN current_space_id bigint, ADD COLUMN assigned_space_id bigint,
    ADD COLUMN current_box_id bigint, ADD COLUMN assigned_box_id bigint;
DROP TRIGGER aggregations_govern_location_change ON public.aggregations;
DROP FUNCTION public.allow_governed_aggregation_location_change();
ALTER TABLE public.aggregations ADD CONSTRAINT aggregation_current_space_id_fk FOREIGN KEY (current_space_id) REFERENCES public.spaces(id);
CREATE INDEX aggregation_current_space_id_index ON public.aggregations(current_space_id) WHERE current_space_id IS NOT NULL;
ALTER TABLE public.aggregations ADD CONSTRAINT aggregation_current_box_id_fk FOREIGN KEY (current_box_id) REFERENCES public.physical_boxes(id);
CREATE INDEX aggregation_current_box_id_index ON public.aggregations(current_box_id) WHERE current_box_id IS NOT NULL;
ALTER TABLE public.aggregations ADD CONSTRAINT aggregation_assigned_space_id_fk FOREIGN KEY (assigned_space_id) REFERENCES public.spaces(id);
CREATE INDEX aggregation_assigned_space_id_index ON public.aggregations(assigned_space_id) WHERE assigned_space_id IS NOT NULL;
ALTER TABLE public.aggregations ADD CONSTRAINT aggregation_assigned_box_id_fk FOREIGN KEY (assigned_box_id) REFERENCES public.physical_boxes(id);
CREATE INDEX aggregation_assigned_box_id_index ON public.aggregations(assigned_box_id) WHERE assigned_box_id IS NOT NULL;
ALTER TABLE public.aggregations ADD CONSTRAINT assigned_space_value CHECK (assigned_space_id IS NULL OR assigned_space_id=-2 OR assigned_space_id>0);
CREATE FUNCTION public.physical_location_address(p_space bigint) RETURNS text LANGUAGE sql STABLE STRICT AS $$
    SELECT CASE p_space WHEN -2 THEN 'Missing' WHEN -3 THEN 'Outside registered spaces'
           ELSE public.space_full_address(p_space) END
$$;

CREATE FUNCTION public.physical_location_ids(p_id bigint)
RETURNS TABLE(current_id bigint,assigned_id bigint,current_source bigint,assigned_source bigint)
LANGUAGE sql STABLE AS $$
    WITH RECURSIVE parents AS (
        SELECT id,parent_aggregation_id,current_space_id,assigned_space_id,0 AS depth FROM public.aggregations WHERE id=p_id
          AND disposition_private.physical_item_remaining('aggregations',id)
        UNION ALL SELECT a.id,a.parent_aggregation_id,a.current_space_id,a.assigned_space_id,p.depth+1
        FROM parents p JOIN public.aggregations a ON a.id=p.parent_aggregation_id
    ) SELECT (array_agg(current_space_id ORDER BY depth) FILTER (WHERE current_space_id IS NOT NULL))[1],
             (array_agg(assigned_space_id ORDER BY depth) FILTER (WHERE assigned_space_id IS NOT NULL))[1],
             (array_agg(id ORDER BY depth) FILTER (WHERE current_space_id IS NOT NULL))[1],
             (array_agg(id ORDER BY depth) FILTER (WHERE assigned_space_id IS NOT NULL))[1] FROM parents
$$;


CREATE FUNCTION public.physical_site_readable(p_site bigint) RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT coalesce((SELECT public.space_site_access(id,'spaces.administer') OR
        (publication='published' AND (public.space_site_access(id,'spaces.view')
            OR public.space_site_access(id,'aggregation.location.change'))) FROM public.space_sites WHERE id=p_site),false)
$$;

CREATE FUNCTION public.physical_readable_space(p_space bigint) RETURNS bigint LANGUAGE sql STABLE STRICT AS $$
    SELECT CASE WHEN p_space IN (-2,-3) OR EXISTS(SELECT FROM public.spaces s
        WHERE s.id=p_space AND public.physical_site_readable(s.site_id)) THEN p_space END
$$;

CREATE FUNCTION public.physical_visible_address(p_space bigint) RETURNS text LANGUAGE sql STABLE STRICT AS $$
    SELECT public.physical_location_address(public.physical_readable_space(p_space))
$$;

CREATE OR REPLACE FUNCTION public.aggregation_effective_current_location(p_aggregation_id bigint) RETURNS text
    LANGUAGE sql STABLE
    AS $$
 SELECT public.physical_visible_address(current_id) FROM public.physical_location_ids(p_aggregation_id)
$$;
CREATE OR REPLACE FUNCTION public.aggregation_effective_current_location_source_id(p_aggregation_id bigint) RETURNS bigint
    LANGUAGE sql STABLE
    AS $$
 SELECT current_source FROM public.physical_location_ids(p_aggregation_id)
$$;
CREATE OR REPLACE FUNCTION public.aggregation_effective_assigned_location(p_aggregation_id bigint) RETURNS text
    LANGUAGE sql STABLE
    AS $$
 SELECT public.physical_visible_address(assigned_id) FROM public.physical_location_ids(p_aggregation_id)
$$;
CREATE OR REPLACE FUNCTION public.aggregation_effective_assigned_location_source_id(p_aggregation_id bigint) RETURNS bigint
    LANGUAGE sql STABLE
    AS $$
 SELECT assigned_source FROM public.physical_location_ids(p_aggregation_id)
$$;
CREATE OR REPLACE FUNCTION public.protect_closed_aggregation_hierarchy() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE closure_source_id bigint;
BEGIN
 IF TG_OP='UPDATE' AND NEW.disposition_status=10 AND disposition_private.destruction_active('finalize',disposition_private.root_id(CASE WHEN TG_TABLE_NAME='aggregations' THEN OLD.id ELSE (to_jsonb(OLD)->>'aggregation_id')::bigint END)) THEN RETURN NEW; END IF;

 IF TG_OP='UPDATE' AND disposition_private.context_operation() IS NOT NULL
 AND (to_jsonb(NEW)-ARRAY['disposition_status','final_disposition_at','final_disposition_by_user_id','disposition_job_id','destruction_number','transfer_number','final_disposition_event_id','version','date_updated'])=(to_jsonb(OLD)-ARRAY['disposition_status','final_disposition_at','final_disposition_by_user_id','disposition_job_id','destruction_number','transfer_number','final_disposition_event_id','version','date_updated']) THEN
  PERFORM disposition_private.require_command(); RETURN NEW;
 END IF;
 IF TG_OP='INSERT' THEN
   IF NEW.parent_aggregation_id IS NOT NULL THEN
     PERFORM assert_aggregation_effectively_open(NEW.parent_aggregation_id);
   END IF;
   RETURN NEW;
 END IF;
 IF TG_OP='DELETE' THEN
   PERFORM assert_aggregation_effectively_open(OLD.id);
   RETURN OLD;
 END IF;
 WITH RECURSIVE ancestors AS (
   SELECT id,parent_aggregation_id,date_closed,0 depth FROM aggregations WHERE id=OLD.id
   UNION ALL
   SELECT parent.id,parent.parent_aggregation_id,parent.date_closed,child.depth+1
   FROM aggregations parent JOIN ancestors child ON parent.id=child.parent_aggregation_id
 )
 SELECT id INTO closure_source_id FROM ancestors
 WHERE date_closed IS NOT NULL ORDER BY depth LIMIT 1;
 IF closure_source_id IS NOT NULL THEN
   IF OLD.parent_aggregation_id IS NULL AND NEW.parent_aggregation_id IS NULL
      AND NEW.classification_id IS DISTINCT FROM OLD.classification_id
      AND (to_jsonb(NEW)-ARRAY['classification_id','version'])=(to_jsonb(OLD)-ARRAY['classification_id','version'])
      AND current_user_can_aggregation_operation(OLD.id,'aggregation.reclassify','aggregation.reclassify') THEN RETURN NEW; END IF;
   IF current_setting('app.vital_status_change_authorized',true)='authorized'
      AND NEW.is_vital IS DISTINCT FROM OLD.is_vital
      AND (to_jsonb(NEW)-'is_vital'-'version')=(to_jsonb(OLD)-'is_vital'-'version') THEN
     RETURN NEW;
   END IF;
   IF current_setting('app.location_change_authorized',true)='authorized'
      AND (NEW.assigned_space_id IS DISTINCT FROM OLD.assigned_space_id
           OR NEW.current_space_id IS DISTINCT FROM OLD.current_space_id OR NEW.current_box_id IS DISTINCT FROM OLD.current_box_id OR NEW.assigned_box_id IS DISTINCT FROM OLD.assigned_box_id)
      AND (to_jsonb(NEW)-'assigned_space_id'-'current_space_id'-'assigned_box_id'-'current_box_id'-'version')
          =(to_jsonb(OLD)-'assigned_space_id'-'current_space_id'-'assigned_box_id'-'current_box_id'-'version') THEN
     RETURN NEW;
   END IF;
   IF current_setting('app.review_date_change_authorized',true)='authorized'
      AND NEW.date_of_next_review IS DISTINCT FROM OLD.date_of_next_review
      AND (to_jsonb(NEW)-'date_of_next_review'-'version')=(to_jsonb(OLD)-'date_of_next_review'-'version') THEN
     RETURN NEW;
   END IF;
   IF current_setting('app.security_level_change_authorized',true)='authorized'
      AND NEW.security_level_id IS DISTINCT FROM OLD.security_level_id
      AND (to_jsonb(NEW)-'security_level_id'-'version')=(to_jsonb(OLD)-'security_level_id'-'version') THEN
     RETURN NEW;
   END IF;
   IF closure_source_id=OLD.id AND OLD.date_closed IS NOT NULL
      AND NEW.date_closed IS NULL
      AND (to_jsonb(NEW)-'date_closed'-'version')=(to_jsonb(OLD)-'date_closed'-'version') THEN
     RETURN NEW;
   END IF;
   RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='closed aggregation metadata is immutable';
 END IF;
 RETURN NEW;
END;
$$;
CREATE OR REPLACE FUNCTION public.protect_held_resource() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE blocked boolean;
DECLARE allowed_old jsonb;
DECLARE allowed_new jsonb;
BEGIN
    PERFORM lock_hold_policy_shared();
    -- Recording an immutable physical outcome or redirecting preserved material
    -- changes only disposition bookkeeping; the hold and all content remain.
    IF TG_OP='UPDATE' AND disposition_private.context_operation() IN ('job_terminate','resolve_partial')
      AND disposition_private.recovery_active(NULL,disposition_private.root_id(CASE WHEN TG_TABLE_NAME='aggregations' THEN OLD.id ELSE (to_jsonb(OLD)->>'aggregation_id')::bigint END),NEW.disposition_status)
      AND ((OLD.disposition_status=6 AND NEW.disposition_status IN (10,13)) OR (OLD.disposition_status=13 AND NEW.disposition_status BETWEEN 2 AND 5))
      AND (to_jsonb(NEW)-ARRAY['disposition_status','version','final_disposition_at','final_disposition_by_user_id','disposition_job_id','destruction_number','final_disposition_event_id'])=(to_jsonb(OLD)-ARRAY['disposition_status','version','final_disposition_at','final_disposition_by_user_id','disposition_job_id','destruction_number','final_disposition_event_id']) THEN
        PERFORM disposition_private.require_command(); RETURN NEW;
    END IF;

    -- Leaving a job/terminating it restores eligibility and preserves the hold.
    -- This is status-only bookkeeping, never destruction or a metadata override.
    IF TG_OP='UPDATE' AND disposition_private.context_operation() IN ('membership_remove','job_terminate')
      AND OLD.disposition_status BETWEEN 6 AND 9 AND NEW.disposition_status=OLD.disposition_status-4
      AND (to_jsonb(NEW)-ARRAY['disposition_status','version'])=(to_jsonb(OLD)-ARRAY['disposition_status','version']) THEN
        PERFORM disposition_private.require_command(); RETURN NEW;
    END IF;
    IF TG_OP='UPDATE' AND disposition_private.hook_applying()
      AND OLD.disposition_status BETWEEN 1 AND 9 AND NEW.disposition_status BETWEEN 1 AND 9
      AND (to_jsonb(NEW)-ARRAY['disposition_status','version'])=(to_jsonb(OLD)-ARRAY['disposition_status','version']) THEN
        PERFORM disposition_private.require_command(); RETURN NEW;
    END IF;
    -- Eligibility bookkeeping does not alter content, hold assignments or held metadata.
    -- Acceleration's separate closure update still passes the ordinary hold guard.
    IF TG_OP='UPDATE' AND OLD.disposition_status=1 AND NEW.disposition_status BETWEEN 2 AND 5
      AND disposition_private.context_operation() IN ('eligibility_evaluate','eligibility_accelerate')
      AND (to_jsonb(NEW)-ARRAY['disposition_status','version'])=(to_jsonb(OLD)-ARRAY['disposition_status','version']) THEN
        PERFORM disposition_private.require_command(); RETURN NEW;
    END IF;
    IF TG_OP='DELETE' THEN
        IF TG_TABLE_NAME='aggregations' THEN
            WITH RECURSIVE subtree AS (
                SELECT OLD.id AS id UNION ALL
                SELECT child.id FROM aggregations child JOIN subtree parent ON child.parent_aggregation_id=parent.id
            )
            SELECT EXISTS(
                SELECT 1 FROM subtree WHERE resource_has_effective_hold('aggregation',subtree.id)
                UNION ALL
                SELECT 1 FROM records record JOIN subtree ON subtree.id=record.aggregation_id
                WHERE resource_has_effective_hold('record',record.id)
            ) INTO blocked;
        ELSE
            blocked:=resource_has_effective_hold('record',OLD.id);
        END IF;
        IF blocked THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='effective_hold_prevents_deletion'; END IF;
        RETURN OLD;
    END IF;

    IF TG_TABLE_NAME='aggregations' THEN
        blocked:=resource_state_changes_blocked('aggregation',OLD.id);
        IF NEW.parent_aggregation_id IS DISTINCT FROM OLD.parent_aggregation_id THEN
            IF blocked OR (NEW.parent_aggregation_id IS NOT NULL AND EXISTS(
                SELECT 1 FROM effective_holds_for_aggregation(NEW.parent_aggregation_id) WHERE preserve_resource_state
            )) THEN
                RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='effective_hold_prevents_metadata_change';
            END IF;
            IF EXISTS(
                WITH old_holds AS (SELECT hold_id FROM effective_holds_for_aggregation(OLD.id)),
                     new_ancestor_holds AS (
                         SELECT hold_id FROM effective_holds_for_aggregation(NEW.parent_aggregation_id)
                         UNION SELECT hold_id FROM hold_aggregation_assignments WHERE aggregation_id=OLD.id AND hold_is_effective(hold_id)
                     ), changed AS ((SELECT * FROM old_holds EXCEPT SELECT * FROM new_ancestor_holds)
                                    UNION (SELECT * FROM new_ancestor_holds EXCEPT SELECT * FROM old_holds))
                SELECT 1 FROM changed WHERE NOT current_hold_actor_is_manager(changed.hold_id)
            ) THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='hold_held_item_management_required_for_held_move'; END IF;
        END IF;
        IF blocked THEN
            allowed_old:=to_jsonb(OLD)-ARRAY['security_level_id','owning_org_unit_id','assigned_space_id','current_space_id','assigned_box_id','current_box_id',
                'inherit_acl_from_parent','resource_acl_version','child_aggregation_acl_version','child_record_acl_version','version'];
            allowed_new:=to_jsonb(NEW)-ARRAY['security_level_id','owning_org_unit_id','assigned_space_id','current_space_id','assigned_box_id','current_box_id',
                'inherit_acl_from_parent','resource_acl_version','child_aggregation_acl_version','child_record_acl_version','version'];
            IF allowed_old IS DISTINCT FROM allowed_new THEN
                RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='effective_hold_prevents_metadata_change';
            END IF;
        END IF;
    ELSE
        blocked:=resource_state_changes_blocked('record',OLD.id);
        IF NEW.aggregation_id IS DISTINCT FROM OLD.aggregation_id THEN
            IF blocked OR EXISTS(SELECT 1 FROM effective_holds_for_aggregation(NEW.aggregation_id)
                                 WHERE preserve_resource_state) THEN
                RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='effective_hold_prevents_metadata_change';
            END IF;
            IF EXISTS(
                WITH old_holds AS (SELECT hold_id FROM effective_holds_for_record(OLD.id)),
                     new_holds AS (
                         SELECT hold_id FROM effective_holds_for_aggregation(NEW.aggregation_id)
                         UNION SELECT hold_id FROM hold_record_assignments WHERE record_id=OLD.id AND hold_is_effective(hold_id)
                     ), changed AS ((SELECT * FROM old_holds EXCEPT SELECT * FROM new_holds)
                                    UNION (SELECT * FROM new_holds EXCEPT SELECT * FROM old_holds))
                SELECT 1 FROM changed WHERE NOT current_hold_actor_is_manager(changed.hold_id)
            ) THEN RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='hold_held_item_management_required_for_held_move'; END IF;
        END IF;
        IF blocked THEN
            allowed_old:=to_jsonb(OLD)-ARRAY['security_level_id','owning_org_unit_id','inherit_acl_from_parent',
                'resource_acl_version','version'];
            allowed_new:=to_jsonb(NEW)-ARRAY['security_level_id','owning_org_unit_id','inherit_acl_from_parent',
                'resource_acl_version','version'];
            IF allowed_old IS DISTINCT FROM allowed_new THEN
                RAISE EXCEPTION USING ERRCODE='P0001',MESSAGE='effective_hold_prevents_metadata_change';
            END IF;
        END IF;
    END IF;
    RETURN NEW;
END;
$$;
CREATE OR REPLACE FUNCTION disposition_private.retain_unit(p_job bigint, p_root bigint, p_run bigint, p_event bigint, p_at timestamp with time zone, p_executor bigint, p_name text) RETURNS void
    LANGUAGE plpgsql
    AS $$
DECLARE physical_id bigint;rule jsonb;due timestamptz;acceleration jsonb;item record;
BEGIN
 IF NOT disposition_private.destruction_active('finalize',p_root) THEN RAISE EXCEPTION 'disposition_destruction_command_required'; END IF;
 DELETE FROM public.physical_location_upgrade_map WHERE aggregation_id IN (SELECT disposition_private.unit_ids(p_root));
 DELETE FROM public.physical_custody WHERE aggregation_id IN (SELECT disposition_private.unit_ids(p_root));
 PERFORM disposition_private.capture_retiring_identities(p_root);
 SELECT id INTO physical_id FROM disposition_physical_confirmations WHERE job_id=p_job;
 SELECT e.rule_snapshot,e.calculated_disposition_at INTO rule,due FROM disposition_private.eligibility(p_root) e;
 SELECT coalesce(jsonb_agg(disposition_private.retained_json(metadata) ORDER BY id),'[]') INTO acceleration FROM event_history WHERE entity_type='aggregation' AND entity_id=p_root AND operation IN ('DISPOSITION_ACCELERATED','DISPOSITION_RECALCULATED');
 INSERT INTO disposition_retained_records(resource_kind,resource_id,root_id,job_id,run_id,parent_resource_id,classification_id,owning_org_unit_id,date_closed,calculated_disposition_at,rule_snapshot,acceleration,security_level_id,access_snapshot,medium,destruction_number,executor_user_id,executor_name,destroyed_at,physical_confirmation_id,digital_confirmation_event_id,final_event_id,method)
 SELECT 'aggregation',a.id,p_root,p_job,p_run,a.parent_aggregation_id,root.classification_id,a.owning_org_unit_id,root.date_closed,due,rule,acceleration,a.security_level_id,
 jsonb_build_object('inherit_acl_from_parent',a.inherit_acl_from_parent,'resource_acl_version',a.resource_acl_version,'grants',(SELECT coalesce(jsonb_agg(to_jsonb(g)-'id'),'[]') FROM aggregation_acl_grants g WHERE g.aggregation_id=a.id)),a.medium,j.destruction_number,p_executor,p_name,p_at,physical_id,CASE WHEN p_run IS NOT NULL THEN p_event END,p_event,CASE WHEN p_run IS NULL THEN 'confirmed_physical' ELSE 'postgresql_transactional_erasure' END
 FROM aggregations a JOIN aggregations root ON root.id=p_root JOIN disposition_jobs j ON j.id=p_job WHERE a.id IN (SELECT disposition_private.unit_ids(p_root));
 INSERT INTO disposition_retained_records(resource_kind,resource_id,root_id,job_id,run_id,parent_resource_id,classification_id,owning_org_unit_id,date_closed,calculated_disposition_at,rule_snapshot,acceleration,security_level_id,access_snapshot,medium,destruction_number,executor_user_id,executor_name,destroyed_at,physical_confirmation_id,digital_confirmation_event_id,final_event_id,method)
 SELECT 'record',r.id,p_root,p_job,p_run,r.aggregation_id,root.classification_id,r.owning_org_unit_id,root.date_closed,due,rule,acceleration,r.security_level_id,
 jsonb_build_object('inherit_acl_from_parent',r.inherit_acl_from_parent,'resource_acl_version',r.resource_acl_version,'grants',(SELECT coalesce(jsonb_agg(to_jsonb(g)-'id'),'[]') FROM record_acl_grants g WHERE g.record_id=r.id)),r.medium,j.destruction_number,p_executor,p_name,p_at,physical_id,CASE WHEN p_run IS NOT NULL THEN p_event END,p_event,CASE WHEN p_run IS NULL THEN 'confirmed_physical' ELSE 'postgresql_transactional_erasure' END
 FROM records r JOIN aggregations root ON root.id=p_root JOIN disposition_jobs j ON j.id=p_job WHERE r.aggregation_id IN (SELECT disposition_private.unit_ids(p_root));
 -- The retained resource keeps its type for access decisions. Its descriptive
 -- metadata is erased in the same transaction as the other business values.
 DELETE FROM resource_type_values WHERE kind='aggregation' AND resource_id IN (SELECT disposition_private.unit_ids(p_root));
 DELETE FROM resource_type_values WHERE kind='record' AND resource_id IN
   (SELECT id FROM records WHERE aggregation_id IN (SELECT disposition_private.unit_ids(p_root)));
 DELETE FROM user_favourite_aggregations WHERE aggregation_id IN (SELECT disposition_private.unit_ids(p_root));
 DELETE FROM user_favourite_records WHERE record_id IN (SELECT id FROM records WHERE aggregation_id IN (SELECT disposition_private.unit_ids(p_root)));
 UPDATE aggregations SET disposition_status=10,description=NULL,date_opened=NULL,date_created=p_at,date_of_next_review=NULL,assigned_space_id=NULL,current_space_id=NULL,assigned_box_id=NULL,current_box_id=NULL,
 final_disposition_at=p_at,final_disposition_by_user_id=p_executor,disposition_job_id=p_job,destruction_number=(SELECT destruction_number FROM disposition_jobs WHERE id=p_job),final_disposition_event_id=p_event
 WHERE id IN (SELECT disposition_private.unit_ids(p_root));
 UPDATE records SET disposition_status=10,description=NULL,date_originated=NULL,date_created=p_at,date_of_next_review=NULL,
 final_disposition_at=p_at,final_disposition_by_user_id=p_executor,disposition_job_id=p_job,destruction_number=(SELECT destruction_number FROM disposition_jobs WHERE id=p_job),final_disposition_event_id=p_event
 WHERE aggregation_id IN (SELECT disposition_private.unit_ids(p_root));
END $$;
CREATE OR REPLACE VIEW public.authorized_aggregations_for_search AS
 SELECT resource.id,
    resource.parent_aggregation_id,
    resource.classification_id,
    resource.aggregation_number,
    resource.title,
    resource.description,
    resource.date_created,
    resource.date_opened,
    resource.date_closed,
    resource.security_level_id,
    resource.inherit_acl_from_parent,
    resource.default_child_aggregation_acl_mode,
    resource.resource_acl_version,
    resource.child_aggregation_acl_version,
    resource.child_record_acl_version,
    resource.version,
    resource.owning_org_unit_id,
    resource.medium,
    resource.is_vital,
    resource.date_of_next_review,
    public.physical_visible_address(resource.assigned_space_id) AS assigned_location,
    public.physical_visible_address(resource.current_space_id) AS current_location,
        CASE
            WHEN (resource.disposition_status <> 10) THEN public.aggregation_effective_assigned_location(resource.id)
            ELSE NULL::text
        END AS effective_assigned_location,
        CASE
            WHEN (resource.disposition_status <> 10) THEN public.aggregation_effective_current_location(resource.id)
            ELSE NULL::text
        END AS effective_current_location,
        CASE
            WHEN ((resource.disposition_status <> 10) AND public.current_user_can_view_aggregation(public.aggregation_effective_assigned_location_source_id(resource.id))) THEN public.aggregation_effective_assigned_location_source_id(resource.id)
            ELSE NULL::bigint
        END AS effective_assigned_location_source_aggregation_id,
        CASE
            WHEN ((resource.disposition_status <> 10) AND public.current_user_can_view_aggregation(public.aggregation_effective_current_location_source_id(resource.id))) THEN public.aggregation_effective_current_location_source_id(resource.id)
            ELSE NULL::bigint
        END AS effective_current_location_source_aggregation_id,
    (hold_state.effective_hold_count > 0) AS on_effective_hold,
    hold_state.resource_state_changes_blocked,
    hold_state.effective_hold_ids,
    resource.disposition_status,
    resource.final_disposition_at,
    resource.final_disposition_by_user_id,
    resource.disposition_job_id,
    resource.destruction_number,
    resource.transfer_number,
    resource.final_disposition_event_id
   FROM (public.aggregations resource
     CROSS JOIN LATERAL ( SELECT (count(*))::integer AS effective_hold_count,
            COALESCE(bool_or(effective.preserve_resource_state), false) AS resource_state_changes_blocked,
            COALESCE(array_agg(effective.hold_id ORDER BY effective.hold_id), '{}'::bigint[]) AS effective_hold_ids
           FROM public.effective_holds_for_aggregation(resource.id) effective(hold_id, code, name, preserve_resource_state, is_direct, is_inherited, nearest_assigned_aggregation_id)) hold_state)
  WHERE ((resource.disposition_status <> ALL (ARRAY[10, 11, 12])) OR (disposition_private.can_manage() AND ((resource.disposition_status <> 10) OR disposition_private.retained_access('aggregation'::text, resource.id, false))));

DO $$
DECLARE r record;
BEGIN
 PERFORM set_config('app.location_change_authorized','authorized',true),set_config('app.event_source','migration',true);
 FOR r IN SELECT m.* FROM public.physical_location_upgrade_map m JOIN public.aggregations a ON a.id=m.aggregation_id
       WHERE m.original_value=CASE m.field_name WHEN 'current_location' THEN a.current_location ELSE a.assigned_location END
       ORDER BY m.aggregation_id,m.field_name
 LOOP
    IF r.space_id>0 THEN PERFORM public.check_physical_destination(r.space_id,NULL,false,r.box_id IS NOT NULL); END IF;
    PERFORM set_config('app.change_reason',r.review_note,true);
    IF r.field_name='assigned_location' THEN
      UPDATE public.aggregations SET assigned_space_id=r.space_id,assigned_box_id=r.box_id WHERE id=r.aggregation_id;
    ELSE
      UPDATE public.aggregations SET current_space_id=r.space_id,current_box_id=r.box_id WHERE id=r.aggregation_id;
    END IF;
 END LOOP;
END $$;
SET CONSTRAINTS ALL IMMEDIATE;
ALTER TABLE public.aggregations DROP COLUMN current_location, DROP COLUMN assigned_location;
CREATE FUNCTION public.physical_space_claims(p_space bigint)
RETURNS TABLE(aggregation_id bigint,present boolean,home boolean) LANGUAGE sql STABLE AS $$
    WITH RECURSIVE paths(id,side) AS (
        (SELECT id,1 FROM public.aggregations WHERE current_space_id=p_space
         UNION ALL SELECT id,2 FROM public.aggregations WHERE assigned_space_id=p_space)
        UNION ALL SELECT a.id,p.side FROM paths p JOIN public.aggregations a ON a.parent_aggregation_id=p.id
        WHERE CASE p.side WHEN 1 THEN a.current_space_id IS NULL ELSE a.assigned_space_id IS NULL END
    ) SELECT a.id,bool_or(p.side=1),bool_or(p.side=2) FROM paths p JOIN public.aggregations a ON a.id=p.id
      WHERE a.medium IN ('mixed','physical') AND (a.current_space_id IS NOT NULL OR a.assigned_space_id IS NOT NULL)
        AND a.disposition_status<>10 AND disposition_private.physical_item_remaining('aggregations',a.id)
      GROUP BY a.id
$$;

CREATE FUNCTION public.physical_space_measures(p_space bigint)
RETURNS TABLE(occupied bigint,reserved bigint,available bigint,full boolean) LANGUAGE sql STABLE AS $$
    WITH RECURSIVE tree AS (
        SELECT id,space_type,site_id,hierarchy_id FROM public.spaces WHERE id=p_space AND id>0
        UNION ALL SELECT s.id,s.space_type,s.site_id,s.hierarchy_id FROM public.spaces s JOIN tree t ON t.id=s.parent_id
    ), leaves AS (
        SELECT t.id,t.space_type,c.terminal_limit FROM tree t JOIN public.space_sites c ON c.id=t.site_id
        JOIN public.space_hierarchies h ON h.id=t.hierarchy_id WHERE t.space_type=h.levels[cardinality(h.levels)]
    ), totals AS (
        SELECT l.*,CASE WHEN l.space_type='slot' THEN x.here::int ELSE a.here END AS here,
            CASE WHEN l.space_type='slot' THEN (x.at_home OR a.at_home>0)::int ELSE a.at_home END AS at_home,
            CASE WHEN l.space_type='slot' THEN (NOT (x.here OR x.at_home OR a.at_home>0))::int
                 ELSE l.terminal_limit-a.claimed END AS free,
            CASE WHEN l.space_type='slot' THEN x.here ELSE a.here>=l.terminal_limit END AS is_full
        FROM leaves l CROSS JOIN LATERAL (
            SELECT EXISTS(SELECT FROM public.physical_boxes WHERE current_space_id=l.id) AS here,
                EXISTS(SELECT FROM public.physical_boxes WHERE assigned_space_id=l.id) AS at_home
        ) x CROSS JOIN LATERAL (
            SELECT count(*) FILTER(WHERE present) AS here,count(*) FILTER(WHERE home) AS at_home,count(*) AS claimed
            FROM public.physical_space_claims(l.id)
        ) a
    ) SELECT coalesce(sum(here),0)::bigint,coalesce(sum(at_home),0)::bigint,
        CASE WHEN count(free)=count(*) THEN sum(free)::bigint END,
        CASE WHEN count(is_full)=count(*) THEN bool_and(is_full) END FROM totals
$$;

-- Dispatch and receipt supply this evidence. A manual location change cannot create it.
CREATE TABLE public.physical_custody (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    aggregation_id bigint NOT NULL REFERENCES public.aggregations(id),
    custodian_id bigint NOT NULL REFERENCES public.users(id),
    last_space_id bigint REFERENCES public.spaces(id) CHECK (last_space_id>0),
    taken_to text,
    dispatched_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    received_at timestamptz CHECK (received_at>=dispatched_at)
);
CREATE UNIQUE INDEX physical_active_custody ON public.physical_custody(aggregation_id) WHERE received_at IS NULL;
REVOKE ALL ON public.physical_custody FROM PUBLIC;

CREATE FUNCTION public.check_physical_custody_location() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE item bigint;
BEGIN
    IF TG_OP='UPDATE' AND OLD.aggregation_id<>NEW.aggregation_id THEN
        RAISE EXCEPTION 'The custody item cannot change' USING ERRCODE='23514';
    END IF;
    item:=CASE WHEN TG_OP='DELETE' THEN OLD.aggregation_id ELSE NEW.aggregation_id END;
    IF EXISTS(SELECT FROM public.aggregations a WHERE a.id=item AND a.current_space_id=-3)
       AND NOT EXISTS(SELECT FROM public.physical_custody c WHERE c.aggregation_id=item AND c.received_at IS NULL) THEN
        RAISE EXCEPTION 'Outside registered spaces requires active custody' USING ERRCODE='23514';
    END IF;
    RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER physical_custody_location AFTER DELETE OR UPDATE ON public.physical_custody
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.check_physical_custody_location();

-- Serialize physical content changes with moves of the containing aggregation.
CREATE FUNCTION public.physical_lock_contents() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE parents bigint[]; key bigint;
BEGIN
    IF NEW.medium='digital' AND (TG_OP='INSERT' OR OLD.medium='digital') THEN RETURN NEW; END IF;
    IF TG_TABLE_NAME='records' THEN
        parents:=ARRAY[NEW.aggregation_id,CASE WHEN TG_OP='UPDATE' THEN OLD.aggregation_id END];
    ELSE
        parents:=ARRAY[coalesce(NEW.parent_aggregation_id,NEW.id),
                       CASE WHEN TG_OP='UPDATE' THEN coalesce(OLD.parent_aggregation_id,OLD.id) END];
    END IF;
    FOR key IN SELECT DISTINCT coalesce(disposition_private.root_id(id),id) AS root_id FROM unnest(parents) id
        WHERE id IS NOT NULL ORDER BY root_id LOOP
        PERFORM pg_advisory_xact_lock(hashtextextended('physical-storage-root/'||key::text,0));
    END LOOP;
    RETURN NEW;
END $$;
CREATE TRIGGER physical_contents_lock BEFORE INSERT OR UPDATE OF parent_aggregation_id,medium,security_level_id,
    current_space_id,assigned_space_id,current_box_id,assigned_box_id ON public.aggregations
    FOR EACH ROW EXECUTE FUNCTION public.physical_lock_contents();
CREATE TRIGGER physical_contents_lock BEFORE INSERT OR UPDATE OF aggregation_id,security_level_id,medium ON public.records
    FOR EACH ROW EXECUTE FUNCTION public.physical_lock_contents();

CREATE FUNCTION public.physical_check_unit() RETURNS trigger LANGUAGE plpgsql AS $$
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
    PERFORM public.check_placement_sites(ARRAY[old_current,home,coalesce(NEW.current_space_id,parent_values.current_id),
       coalesce(NEW.assigned_space_id,parent_values.assigned_id)]);
    FOR side IN 1..2 LOOP
        dest:=CASE side WHEN 1 THEN NEW.current_space_id ELSE NEW.assigned_space_id END;
        container:=CASE side WHEN 1 THEN NEW.current_box_id ELSE NEW.assigned_box_id END;
        IF container IS NOT NULL THEN
            SELECT * INTO box FROM public.physical_boxes WHERE id=container FOR UPDATE;
            IF NOT FOUND OR dest IS NULL OR dest<=0 OR dest IS DISTINCT FROM
               (CASE side WHEN 1 THEN box.current_space_id ELSE box.assigned_space_id END) THEN
                RAISE EXCEPTION 'The box and the aggregation must have the same location' USING ERRCODE='23514';
            END IF;
        END IF;
        IF TG_OP='UPDATE' AND dest IS NOT DISTINCT FROM (CASE side WHEN 1 THEN OLD.current_space_id ELSE OLD.assigned_space_id END)
           AND container IS NOT DISTINCT FROM (CASE side WHEN 1 THEN OLD.current_box_id ELSE OLD.assigned_box_id END) THEN CONTINUE; END IF;
        IF dest IS NULL AND (NEW.current_space_id IS NOT NULL OR NEW.assigned_space_id IS NOT NULL) THEN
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

CREATE TRIGGER physical_unit_placement BEFORE INSERT OR UPDATE OF current_space_id,assigned_space_id,current_box_id,assigned_box_id
ON public.aggregations FOR EACH ROW EXECUTE FUNCTION public.physical_check_unit();

CREATE FUNCTION public.physical_check_space_load(p_space bigint) RETURNS void LANGUAGE plpgsql AS $$
DECLARE dest record;
BEGIN
    IF p_space IS NULL OR p_space<1 THEN RETURN; END IF;
    SELECT s.id,s.space_type,s.security_level_id,c.terminal_limit,c.box_usage,sl.level_number AS ceiling INTO dest
        FROM public.spaces s JOIN public.space_sites c ON c.id=s.site_id
        JOIN public.security_levels sl ON sl.id=s.security_level_id WHERE s.id=p_space;
    IF NOT FOUND THEN RETURN; END IF;
    IF dest.space_type<>'slot' AND dest.terminal_limit IS NOT NULL AND
       (SELECT count(*) FROM public.physical_space_claims(p_space))>dest.terminal_limit THEN
        RAISE EXCEPTION 'The space has insufficient capacity' USING ERRCODE='23514';
    END IF;
    IF EXISTS (WITH RECURSIVE units(id,side) AS (
            (SELECT id,1 FROM public.aggregations WHERE current_space_id=p_space UNION ALL
             SELECT id,2 FROM public.aggregations WHERE assigned_space_id=p_space)
            UNION ALL SELECT a.id,u.side FROM units u JOIN public.aggregations a ON a.parent_aggregation_id=u.id
              WHERE CASE u.side WHEN 1 THEN a.current_space_id IS NULL ELSE a.assigned_space_id IS NULL END
        ), levels AS (
            SELECT a.security_level_id FROM units u JOIN public.aggregations a ON a.id=u.id WHERE a.medium<>'digital'
            AND disposition_private.physical_item_remaining('aggregations',a.id)
            UNION SELECT r.security_level_id FROM units u JOIN public.records r ON r.aggregation_id=u.id
            WHERE r.medium<>'digital' AND disposition_private.physical_item_remaining('records',r.id)
        ) SELECT FROM levels JOIN public.security_levels sl ON sl.id=levels.security_level_id WHERE sl.level_number>dest.ceiling) THEN
        RAISE EXCEPTION 'Stored material exceeds the space security level' USING ERRCODE='23514';
    END IF;
    IF EXISTS (SELECT FROM public.physical_space_claims(p_space) c JOIN public.aggregations a ON a.id=c.aggregation_id
         WHERE ((dest.space_type='slot' OR dest.box_usage='required') AND
          ((c.present AND a.current_space_id IS NOT NULL AND a.current_box_id IS NULL)
            OR (c.home AND a.assigned_space_id IS NOT NULL AND a.assigned_box_id IS NULL)))
         OR (dest.box_usage='not_used' AND ((c.present AND a.current_box_id IS NOT NULL)
          OR (c.home AND a.assigned_box_id IS NOT NULL)))) THEN
        RAISE EXCEPTION 'The Site box setting prevents this placement' USING ERRCODE='23514';
    END IF;
END $$;

CREATE FUNCTION public.physical_check_box_load(p_box bigint) RETURNS void LANGUAGE plpgsql AS $$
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
    IF (SELECT count(*) FROM public.aggregations WHERE current_box_id=p_box OR assigned_box_id=p_box)>
       (SELECT min(c.box_limit) FROM public.spaces s JOIN public.space_sites c ON c.id=s.site_id
           WHERE s.id IN (b.current_space_id,b.assigned_space_id)) THEN
        RAISE EXCEPTION 'The box has insufficient capacity' USING ERRCODE='23514';
    END IF;
END $$;

CREATE FUNCTION public.physical_check_final_load() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p record;
BEGIN
    IF NEW.current_space_id IS NULL AND NEW.assigned_space_id IS NULL AND TG_TABLE_NAME='aggregations' THEN
        IF TG_OP='INSERT' AND (NEW.parent_aggregation_id IS NULL OR
           (NOT EXISTS(SELECT FROM public.aggregations WHERE current_space_id IS NOT NULL) AND
            NOT EXISTS(SELECT FROM public.aggregations WHERE assigned_space_id IS NOT NULL))) THEN RETURN NULL; END IF;
    END IF;
    IF TG_TABLE_NAME='physical_boxes' THEN PERFORM public.physical_check_box_load(NEW.id);
    ELSE
        PERFORM public.physical_check_box_load(NEW.current_box_id);
        IF NEW.assigned_box_id IS DISTINCT FROM NEW.current_box_id THEN PERFORM public.physical_check_box_load(NEW.assigned_box_id); END IF;
    END IF;
    PERFORM public.physical_check_space_load(NEW.current_space_id);
    IF NEW.assigned_space_id IS DISTINCT FROM NEW.current_space_id THEN PERFORM public.physical_check_space_load(NEW.assigned_space_id); END IF;
    IF TG_TABLE_NAME='aggregations' THEN
      IF NEW.parent_aggregation_id IS NOT NULL THEN
        SELECT * INTO p FROM public.physical_location_ids(NEW.parent_aggregation_id);
        PERFORM public.physical_check_space_load(p.current_id);
        PERFORM public.physical_check_space_load(p.assigned_id);
      END IF;
    END IF;
    RETURN NULL;
END $$;

CREATE CONSTRAINT TRIGGER physical_item_load AFTER INSERT OR UPDATE OF current_space_id,assigned_space_id,
    current_box_id,assigned_box_id,security_level_id,medium,parent_aggregation_id ON public.aggregations
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.physical_check_final_load();
CREATE CONSTRAINT TRIGGER physical_container_load AFTER UPDATE OF current_space_id,assigned_space_id ON public.physical_boxes
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.physical_check_final_load();

CREATE FUNCTION public.physical_release_destroyed_units() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE old_auth text; old_reason text;
BEGIN
    old_auth:=current_setting('app.location_change_authorized',true);
    old_reason:=current_setting('app.change_reason',true);
    PERFORM set_config('app.location_change_authorized','authorized',true),
            set_config('app.change_reason','Physical destruction confirmed',true);
    UPDATE public.aggregations SET current_space_id=NULL,assigned_space_id=NULL,current_box_id=NULL,assigned_box_id=NULL,
        version=version+1 WHERE id IN (SELECT (value->>'id')::bigint FROM jsonb_array_elements(NEW.physical_scope->'aggregations'))
        AND (current_space_id IS NOT NULL OR assigned_space_id IS NOT NULL OR current_box_id IS NOT NULL OR assigned_box_id IS NOT NULL);
    PERFORM set_config('app.location_change_authorized',coalesce(old_auth,''),true),
            set_config('app.change_reason',coalesce(old_reason,''),true);
    RETURN NULL;
END $$;
CREATE TRIGGER physical_release_storage AFTER INSERT ON public.disposition_physical_confirmations
FOR EACH ROW EXECUTE FUNCTION public.physical_release_destroyed_units();

DO $$ DECLARE r record; BEGIN
 FOR r IN SELECT DISTINCT space_id FROM public.physical_location_upgrade_map WHERE space_id>0 LOOP
   PERFORM public.physical_check_space_load(r.space_id);
 END LOOP;
 FOR r IN SELECT DISTINCT box_id FROM public.physical_location_upgrade_map WHERE box_id IS NOT NULL LOOP
   PERFORM public.physical_check_box_load(r.box_id);
 END LOOP;
END $$;
CREATE FUNCTION public.physical_check_storage_policy() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE box_key bigint; space_key bigint; parent_key bigint;
BEGIN
    IF TG_TABLE_NAME='space_sites' THEN
        IF ROW(NEW.box_limit,NEW.box_usage,NEW.terminal_limit) IS NOT DISTINCT FROM ROW(OLD.box_limit,OLD.box_usage,OLD.terminal_limit) THEN RETURN NULL; END IF;
        PERFORM id FROM public.spaces WHERE id=NEW.id FOR UPDATE;
        IF NEW.box_usage='not_used' AND EXISTS(SELECT FROM public.spaces s JOIN public.physical_boxes b
            ON b.current_space_id=s.id OR b.assigned_space_id=s.id WHERE s.site_id=NEW.id) THEN
            RAISE EXCEPTION 'The Site still has placed boxes' USING ERRCODE='23514';
        END IF;
        FOR space_key IN SELECT id FROM public.spaces WHERE site_id=NEW.id LOOP
            PERFORM public.physical_check_space_load(space_key);
        END LOOP;
        FOR box_key IN SELECT DISTINCT b.id FROM public.spaces s JOIN public.physical_boxes b
            ON b.current_space_id=s.id OR b.assigned_space_id=s.id WHERE s.site_id=NEW.id LOOP
            PERFORM public.physical_check_box_load(box_key);
        END LOOP;
    ELSIF TG_TABLE_NAME='spaces' THEN
        PERFORM public.physical_check_space_load(NEW.id);
    ELSIF TG_TABLE_NAME='space_hierarchies' THEN
        IF EXISTS(SELECT FROM public.spaces s WHERE s.hierarchy_id=NEW.id AND s.space_type<>NEW.levels[cardinality(NEW.levels)]
           AND (EXISTS(SELECT FROM public.physical_boxes b WHERE b.current_space_id=s.id OR b.assigned_space_id=s.id)
             OR EXISTS(SELECT FROM public.aggregations a WHERE a.current_space_id=s.id OR a.assigned_space_id=s.id))) THEN
            RAISE EXCEPTION 'The hierarchy change would remove a holding from terminal storage' USING ERRCODE='23514';
        END IF;
    ELSIF TG_TABLE_NAME='security_levels' THEN
        FOR space_key IN SELECT DISTINCT k FROM public.aggregations a
            CROSS JOIN LATERAL (VALUES(a.current_space_id),(a.assigned_space_id)) v(k) WHERE k>0 LOOP
            PERFORM public.physical_check_space_load(space_key);
        END LOOP;
    ELSE
        IF NOT EXISTS(SELECT FROM public.aggregations WHERE current_space_id IS NOT NULL) AND
           NOT EXISTS(SELECT FROM public.aggregations WHERE assigned_space_id IS NOT NULL) THEN RETURN NULL; END IF;
        parent_key:=NEW.aggregation_id;
        FOR space_key IN SELECT DISTINCT k FROM public.physical_location_ids(parent_key) p
            CROSS JOIN LATERAL (VALUES(p.current_id),(p.assigned_id)) v(k) WHERE k>0 LOOP
            PERFORM public.physical_check_space_load(space_key);
        END LOOP;
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER physical_site_capacity AFTER UPDATE OF box_usage,box_limit,terminal_limit ON public.space_sites
    FOR EACH ROW EXECUTE FUNCTION public.physical_check_storage_policy();
CREATE TRIGGER physical_space_ceiling AFTER UPDATE OF security_level_id ON public.spaces
    FOR EACH ROW WHEN (OLD.security_level_id IS DISTINCT FROM NEW.security_level_id) EXECUTE FUNCTION public.physical_check_storage_policy();
CREATE TRIGGER physical_security_order AFTER UPDATE OF level_number ON public.security_levels
    FOR EACH ROW WHEN (OLD.level_number IS DISTINCT FROM NEW.level_number) EXECUTE FUNCTION public.physical_check_storage_policy();
CREATE TRIGGER physical_template_holdings AFTER UPDATE OF levels ON public.space_hierarchies
    FOR EACH ROW WHEN (OLD.levels IS DISTINCT FROM NEW.levels) EXECUTE FUNCTION public.physical_check_storage_policy();
CREATE CONSTRAINT TRIGGER physical_record_ceiling AFTER INSERT OR UPDATE OF security_level_id,aggregation_id,medium ON public.records
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.physical_check_storage_policy();

CREATE FUNCTION public.physical_event_sites_visible(p_old jsonb,p_new jsonb) RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT NOT EXISTS(SELECT FROM (SELECT DISTINCT x.value::bigint AS site FROM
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
CREATE OR REPLACE FUNCTION public.space_history_snapshot(kind text, snapshot jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE STRICT AS $$
DECLARE
    address text;
BEGIN
    IF kind='physical_box' THEN
        RETURN snapshot || jsonb_strip_nulls(jsonb_build_object('site_address',public.space_full_address((snapshot->>'site_id')::bigint),
            'current_address',public.space_full_address((snapshot->>'current_space_id')::bigint),
            'assigned_address',public.space_full_address((snapshot->>'assigned_space_id')::bigint),
            'current_site_id',(SELECT site_id FROM public.spaces WHERE id=(snapshot->>'current_space_id')::bigint),
            'assigned_site_id',(SELECT site_id FROM public.spaces WHERE id=(snapshot->>'assigned_space_id')::bigint)));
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
CREATE OR REPLACE VIEW public.authorized_event_history AS
 WITH history_access AS MATERIALIZED (SELECT public.resource_type_history_access() AS rights)
 SELECT event.id,
    event.occurred_at,
    event.transaction_id,
    event.entity_type,
    event.entity_id,
    event.operation,
        CASE
            WHEN visible.allowed THEN event.actor_user_id
            ELSE NULL::bigint
        END AS actor_user_id,
        CASE
            WHEN visible.allowed THEN event.actor_name
            ELSE NULL::text
        END AS actor_name,
        CASE
            WHEN visible.allowed THEN event.actor_email
            ELSE NULL::text
        END AS actor_email,
    event.actor_type,
    event.source,
    event.request_id,
    event.correlation_id,
        CASE
            WHEN visible.allowed THEN public.resource_type_history_side(event.entity_type,event.before_state,(SELECT rights FROM history_access))
            ELSE NULL::jsonb
        END AS before_state,
        CASE
            WHEN visible.allowed THEN public.resource_type_history_side(event.entity_type,event.after_state,(SELECT rights FROM history_access))
            ELSE NULL::jsonb
        END AS after_state,
        CASE
            WHEN visible.allowed THEN event.changed_fields
            ELSE ARRAY[]::text[]
        END AS changed_fields,
        CASE
            WHEN visible.allowed THEN event.reason
            ELSE NULL::text
        END AS reason,
        CASE
            WHEN visible.allowed THEN public.resource_type_history_metadata(event.entity_type,event.operation,event.metadata,(SELECT rights FROM history_access))
            ELSE jsonb_build_object('redacted', true, 'reason', 'resource_access_denied')
        END AS metadata
   FROM (public.event_history event
     CROSS JOIN LATERAL ( SELECT public.current_user_can_view_event_resource(event.entity_type, event.entity_id, COALESCE(event.before_state,
                CASE
                    WHEN event.operation='RESOURCE_LOCATION_CHANGED' THEN event.metadata->'old'
                    WHEN (event.entity_type ~~ 'disposition_%'::text OR event.operation='TYPE_METADATA_CHANGED') THEN (event.metadata -> 'before'::text)
                    ELSE NULL::jsonb
                END), COALESCE(event.after_state,
                CASE
                    WHEN ((event.entity_type = 'aggregation'::text) AND (event.metadata ? 'recovery_job_id'::text)) THEN event.metadata
                    WHEN event.operation='RESOURCE_LOCATION_CHANGED' THEN event.metadata->'new'
                    WHEN (event.entity_type ~~ 'disposition_%'::text OR event.operation='TYPE_METADATA_CHANGED') THEN (event.metadata -> 'after'::text)
                    ELSE NULL::jsonb
                END)) AS allowed OFFSET 0) visible);
CREATE OR REPLACE FUNCTION public.append_domain_event(event_entity_type text, event_entity_id bigint, event_operation text, event_metadata jsonb DEFAULT '{}'::jsonb, event_reason text DEFAULT NULL::text) RETURNS bigint
    LANGUAGE plpgsql
    AS $$
DECLARE
    event_id         bigint;
    context_user_id text;
BEGIN
    IF btrim(event_entity_type) = '' OR btrim(event_operation) = '' THEN
        RAISE EXCEPTION 'domain event entity type and operation cannot be blank';
    END IF;
    IF jsonb_typeof(event_metadata) <> 'object' THEN
        RAISE EXCEPTION 'domain event metadata must be a JSON object';
    END IF;

    context_user_id := NULLIF(current_setting('app.user_id', true), '');
    INSERT INTO event_history (
        entity_type,
        entity_id,
        operation,
        actor_user_id,
        actor_type,
        source,
        request_id,
        correlation_id,
        reason,
        metadata
    )
    VALUES (
        event_entity_type,
        event_entity_id,
        event_operation,
        context_user_id::bigint,
        COALESCE(NULLIF(current_setting('app.actor_type', true), ''), 'automated_process'),
        COALESCE(NULLIF(current_setting('app.event_source', true), ''), 'database'),
        NULLIF(current_setting('app.request_id', true), '')::uuid,
        NULLIF(current_setting('app.correlation_id', true), '')::uuid,
        CASE WHEN event_operation='RESOURCE_LOCATION_CHANGED' THEN NULL ELSE COALESCE(event_reason, NULLIF(current_setting('app.change_reason', true), '')) END,
        event_metadata
    )
    RETURNING id INTO event_id;
    RETURN event_id;
END;
$$;
CREATE OR REPLACE FUNCTION public.record_space_history() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    previous jsonb;
    following jsonb;
BEGIN
    IF TG_OP<>'INSERT' THEN previous:=public.space_history_snapshot(TG_ARGV[0],to_jsonb(OLD)); END IF;
    IF TG_OP<>'DELETE' THEN following:=public.space_history_snapshot(TG_ARGV[0],to_jsonb(NEW)); END IF;
    INSERT INTO public.event_history(entity_type,entity_id,operation,before_state,after_state,actor_user_id,
        actor_type,source,request_id,correlation_id,reason,metadata,changed_fields)
    VALUES (TG_ARGV[0],coalesce(NEW.id,OLD.id),CASE WHEN TG_OP='INSERT' THEN 'CREATE' ELSE TG_OP END,
        previous,following,public.current_user_id(),
        coalesce(nullif(current_setting('app.actor_type',true),''),'automated_process'),
        coalesce(nullif(current_setting('app.event_source',true),''),'database'),
        nullif(current_setting('app.request_id',true),'')::uuid,
        nullif(current_setting('app.correlation_id',true),'')::uuid,
        CASE WHEN TG_ARGV[0]='physical_box' AND TG_OP='UPDATE' THEN NULL
             ELSE nullif(current_setting('app.change_reason',true),'') END,
        CASE WHEN TG_ARGV[0]='physical_box' AND TG_OP='UPDATE' AND NOT EXISTS (
              SELECT FROM public.aggregations a WHERE a.current_box_id=NEW.id OR a.assigned_box_id=NEW.id)
            THEN jsonb_strip_nulls(jsonb_build_object('movement_reason',nullif(current_setting('app.change_reason',true),'')))
            ELSE '{}'::jsonb END,
        ARRAY(SELECT key FROM jsonb_object_keys(coalesce(previous,'{}')||coalesce(following,'{}')) key
              WHERE previous->key IS DISTINCT FROM following->key ORDER BY key));
    RETURN NULL;
END $$;
INSERT INTO public.schema_migrations(version) VALUES ('138_physical_aggregation_locations');
COMMIT;
