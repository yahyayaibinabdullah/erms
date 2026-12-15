BEGIN;

CREATE FUNCTION public.physical_current_address(p_space bigint,p_box bigint)
RETURNS text LANGUAGE sql STABLE AS $$
    SELECT CASE WHEN p_space IS NOT NULL THEN public.physical_visible_address(p_space)
        WHEN p_box IS NOT NULL AND EXISTS (SELECT FROM public.physical_boxes b
            WHERE b.id=p_box AND public.physical_site_readable(b.site_id))
        THEN 'Awaiting box placement' END
$$;

CREATE OR REPLACE FUNCTION public.physical_location_ids(p_id bigint)
RETURNS TABLE(current_id bigint,assigned_id bigint,current_source bigint,assigned_source bigint)
LANGUAGE sql STABLE AS $$
    WITH RECURSIVE parents AS (
        SELECT id,parent_aggregation_id,current_space_id,assigned_space_id,current_box_id,0 AS depth FROM public.aggregations WHERE id=p_id
          AND disposition_private.physical_item_remaining('aggregations',id)
        UNION ALL SELECT a.id,a.parent_aggregation_id,a.current_space_id,a.assigned_space_id,a.current_box_id,p.depth+1
        FROM parents p JOIN public.aggregations a ON a.id=p.parent_aggregation_id
    ) SELECT (array_agg(current_space_id ORDER BY depth) FILTER (WHERE current_space_id IS NOT NULL OR current_box_id IS NOT NULL))[1],
             (array_agg(assigned_space_id ORDER BY depth) FILTER (WHERE assigned_space_id IS NOT NULL))[1],
             (array_agg(id ORDER BY depth) FILTER (WHERE current_space_id IS NOT NULL OR current_box_id IS NOT NULL))[1],
             (array_agg(id ORDER BY depth) FILTER (WHERE assigned_space_id IS NOT NULL))[1] FROM parents
$$;

CREATE OR REPLACE FUNCTION public.aggregation_effective_current_location(p_aggregation_id bigint) RETURNS text
    LANGUAGE sql STABLE
    AS $$
 SELECT public.physical_current_address(loc.current_id,a.current_box_id)
 FROM public.physical_location_ids(p_aggregation_id) loc LEFT JOIN public.aggregations a ON a.id=loc.current_source
$$;

CREATE OR REPLACE FUNCTION public.physical_space_claims(p_space bigint)
RETURNS TABLE(aggregation_id bigint,present boolean,home boolean) LANGUAGE sql STABLE AS $$
    WITH RECURSIVE paths(id,side) AS (
        (SELECT id,1 FROM public.aggregations WHERE current_space_id=p_space
         UNION ALL SELECT id,2 FROM public.aggregations WHERE assigned_space_id=p_space)
        UNION ALL SELECT a.id,p.side FROM paths p JOIN public.aggregations a ON a.parent_aggregation_id=p.id
        WHERE CASE p.side WHEN 1 THEN a.current_space_id IS NULL AND a.current_box_id IS NULL ELSE a.assigned_space_id IS NULL END
    ) SELECT a.id,bool_or(p.side=1),bool_or(p.side=2) FROM paths p JOIN public.aggregations a ON a.id=p.id
      WHERE a.medium IN ('mixed','physical') AND (a.current_space_id IS NOT NULL OR a.assigned_space_id IS NOT NULL OR a.current_box_id IS NOT NULL)
        AND a.disposition_status<>10 AND disposition_private.physical_item_remaining('aggregations',a.id)
      GROUP BY a.id
$$;

CREATE OR REPLACE FUNCTION public.physical_check_unit() RETURNS trigger LANGUAGE plpgsql AS $$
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
    PERFORM public.check_placement_sites(ARRAY[old_current,home,CASE WHEN NEW.current_box_id IS NOT NULL THEN NEW.current_space_id ELSE coalesce(NEW.current_space_id,parent_values.current_id) END,
       coalesce(NEW.assigned_space_id,parent_values.assigned_id)]);
    IF TG_OP='UPDATE' AND OLD.current_box_id IS NOT NULL AND OLD.current_space_id IS NULL THEN
        PERFORM public.check_placement_sites(ARRAY[b.site_id]) FROM public.physical_boxes b WHERE b.id=OLD.current_box_id;
    END IF;
    FOR side IN 1..2 LOOP
        dest:=CASE side WHEN 1 THEN NEW.current_space_id ELSE NEW.assigned_space_id END;
        container:=CASE side WHEN 1 THEN NEW.current_box_id ELSE NEW.assigned_box_id END;
        IF container IS NOT NULL THEN
            SELECT * INTO box FROM public.physical_boxes WHERE id=container FOR UPDATE;
            IF NOT FOUND OR box.replaced_by_id IS NOT NULL OR (side=2 AND dest IS NULL) OR dest<=0 OR dest IS DISTINCT FROM
               (CASE side WHEN 1 THEN box.current_space_id ELSE box.assigned_space_id END) THEN
                RAISE EXCEPTION 'The box and the aggregation must have the same location' USING ERRCODE='23514';
            END IF;
        END IF;
        IF TG_OP='UPDATE' AND dest IS NOT DISTINCT FROM (CASE side WHEN 1 THEN OLD.current_space_id ELSE OLD.assigned_space_id END)
           AND container IS NOT DISTINCT FROM (CASE side WHEN 1 THEN OLD.current_box_id ELSE OLD.assigned_box_id END) THEN CONTINUE; END IF;
        IF side=1 AND container IS NOT NULL AND dest IS NULL THEN
            PERFORM public.check_placement_sites(ARRAY[box.site_id]);
            IF NOT EXISTS(SELECT FROM public.space_sites cfg WHERE cfg.id=box.site_id
                    AND cfg.publication='published' AND cfg.box_usage<>'not_used' AND public.space_active_path(cfg.id)) THEN
                RAISE EXCEPTION 'The registration Site does not accept new box members' USING ERRCODE='23514';
            END IF;
            CONTINUE;
        END IF;
        IF dest IS NULL AND (NEW.current_space_id IS NOT NULL OR NEW.assigned_space_id IS NOT NULL OR NEW.current_box_id IS NOT NULL) THEN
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

CREATE OR REPLACE FUNCTION public.physical_check_space_load(p_space bigint) RETURNS void LANGUAGE plpgsql AS $$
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
              WHERE CASE u.side WHEN 1 THEN a.current_space_id IS NULL AND a.current_box_id IS NULL ELSE a.assigned_space_id IS NULL END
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

CREATE OR REPLACE FUNCTION public.physical_check_box_load(p_box bigint) RETURNS void LANGUAGE plpgsql AS $$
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
    IF b.current_space_id IS NULL AND EXISTS(SELECT FROM public.aggregations WHERE current_box_id=p_box) THEN
        IF EXISTS(SELECT FROM public.space_sites WHERE id=b.site_id AND box_usage='not_used') THEN
            RAISE EXCEPTION 'The Site does not accept packed boxes' USING ERRCODE='23514';
        END IF;
        IF EXISTS(WITH RECURSIVE contents(id,security_level_id) AS (
                SELECT id,security_level_id FROM public.aggregations WHERE current_box_id=p_box
                UNION ALL SELECT a.id,a.security_level_id FROM contents p JOIN public.aggregations a ON a.parent_aggregation_id=p.id
                    WHERE a.current_box_id IS NULL AND a.current_space_id IS NULL AND a.medium<>'digital'
                    AND disposition_private.physical_item_remaining('aggregations',a.id)
            ), levels AS (SELECT security_level_id FROM contents UNION SELECT r.security_level_id FROM contents p
                JOIN public.records r ON r.aggregation_id=p.id WHERE r.medium<>'digital'
                AND disposition_private.physical_item_remaining('records',r.id))
            SELECT FROM levels JOIN public.security_levels sl ON sl.id=levels.security_level_id
            JOIN public.spaces site ON site.id=b.site_id JOIN public.security_levels ceiling ON ceiling.id=site.security_level_id
            WHERE sl.level_number>ceiling.level_number) THEN
            RAISE EXCEPTION 'Stored material exceeds the Site security level' USING ERRCODE='23514';
        END IF;
    END IF;
    IF (SELECT count(*) FROM public.aggregations WHERE current_box_id=p_box OR assigned_box_id=p_box)>
       (SELECT min(c.box_limit) FROM public.spaces s JOIN public.space_sites c ON c.id=s.site_id
           WHERE s.id IN (coalesce(b.current_space_id,b.site_id),b.assigned_space_id)) THEN
        RAISE EXCEPTION 'The box has insufficient capacity' USING ERRCODE='23514';
    END IF;
END $$;

CREATE OR REPLACE FUNCTION public.physical_check_final_load() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p record;
BEGIN
    IF NEW.current_space_id IS NULL AND NEW.assigned_space_id IS NULL AND TG_TABLE_NAME='aggregations' THEN
        IF TG_OP='INSERT' AND NEW.current_box_id IS NULL AND (NEW.parent_aggregation_id IS NULL OR
           (NOT EXISTS(SELECT FROM public.aggregations WHERE current_space_id IS NOT NULL) AND
            NOT EXISTS(SELECT FROM public.aggregations WHERE assigned_space_id IS NOT NULL) AND
            NOT EXISTS(SELECT FROM public.aggregations WHERE current_box_id IS NOT NULL))) THEN RETURN NULL; END IF;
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
        IF p.current_id IS NULL AND NEW.current_box_id IS NULL AND NEW.current_space_id IS NULL THEN
            PERFORM public.physical_check_box_load(a.current_box_id) FROM public.aggregations a WHERE a.id=p.current_source;
        END IF;
        PERFORM public.physical_check_space_load(p.current_id);
        PERFORM public.physical_check_space_load(p.assigned_id);
      END IF;
    END IF;
    RETURN NULL;
END $$;

CREATE OR REPLACE FUNCTION public.physical_check_storage_policy() RETURNS trigger LANGUAGE plpgsql AS $$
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
            ON coalesce(b.current_space_id,b.site_id)=s.id OR b.assigned_space_id=s.id WHERE s.site_id=NEW.id LOOP
            PERFORM public.physical_check_box_load(box_key);
        END LOOP;
    ELSIF TG_TABLE_NAME='spaces' THEN
        PERFORM public.physical_check_space_load(NEW.id);
        IF NEW.space_type='site' THEN
            PERFORM public.physical_check_box_load(b.id) FROM public.physical_boxes b
                WHERE b.site_id=NEW.id AND b.current_space_id IS NULL;
        END IF;
    ELSIF TG_TABLE_NAME='space_hierarchies' THEN
        IF EXISTS(SELECT FROM public.spaces s WHERE s.hierarchy_id=NEW.id AND s.space_type<>NEW.levels[cardinality(NEW.levels)]
           AND (EXISTS(SELECT FROM public.physical_boxes b WHERE b.current_space_id=s.id OR b.assigned_space_id=s.id)
             OR EXISTS(SELECT FROM public.aggregations a WHERE a.current_space_id=s.id OR a.assigned_space_id=s.id))) THEN
            RAISE EXCEPTION 'The hierarchy change would remove a holding from terminal storage' USING ERRCODE='23514';
        END IF;
    ELSIF TG_TABLE_NAME='security_levels' THEN
        PERFORM public.physical_check_box_load(b.id) FROM public.physical_boxes b WHERE b.current_space_id IS NULL;
        FOR space_key IN SELECT DISTINCT k FROM public.aggregations a
            CROSS JOIN LATERAL (VALUES(a.current_space_id),(a.assigned_space_id)) v(k) WHERE k>0 LOOP
            PERFORM public.physical_check_space_load(space_key);
        END LOOP;
    ELSE
        IF EXISTS(SELECT FROM public.aggregations WHERE current_space_id IS NULL AND current_box_id IS NOT NULL) THEN
            PERFORM public.physical_check_box_load(a.current_box_id) FROM public.physical_location_ids(NEW.aggregation_id) loc
                JOIN public.aggregations a ON a.id=loc.current_source WHERE loc.current_id IS NULL;
        END IF;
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

CREATE OR REPLACE FUNCTION public.guard_box_registration() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    site_key bigint;
    moved boolean;
BEGIN
    site_key:=CASE WHEN TG_OP='DELETE' THEN OLD.site_id ELSE NEW.site_id END;
    IF TG_OP <> 'INSERT' AND OLD.replaced_by_id IS NOT NULL THEN
        RAISE EXCEPTION 'This box is retired' USING ERRCODE='23514';
    END IF;
    IF TG_OP='UPDATE' THEN
        IF ROW(NEW.id,NEW.site_id,NEW.scan_id,NEW.date_created) IS DISTINCT FROM
           ROW(OLD.id,OLD.site_id,OLD.scan_id,OLD.date_created) THEN
            RAISE EXCEPTION 'The box registration cannot change' USING ERRCODE='23514';
        END IF;
        moved:=ROW(NEW.current_space_id,NEW.assigned_space_id) IS DISTINCT FROM
               ROW(OLD.current_space_id,OLD.assigned_space_id);
        IF NEW.replaced_by_id IS NOT NULL AND
           (current_setting('app.replacement_box',true) IS DISTINCT FROM NEW.replaced_by_id::text
            OR NEW.current_space_id IS NOT NULL OR NEW.assigned_space_id IS NOT NULL
            OR NOT EXISTS (SELECT FROM public.physical_boxes b WHERE b.id=NEW.replaced_by_id
                  AND b.replaced_by_id IS NULL AND b.current_space_id IS NULL AND b.assigned_space_id IS NULL
                  AND NOT EXISTS (SELECT FROM public.aggregations a WHERE a.current_box_id=b.id OR a.assigned_box_id=b.id))) THEN
            RAISE EXCEPTION 'Select an empty replacement box' USING ERRCODE='23514';
        END IF;
        IF (NOT moved AND NEW.replaced_by_id IS NULL AND NOT (
             coalesce(current_setting('app.replacement_box',true),'')=NEW.id::text AND
             EXISTS (SELECT FROM public.physical_boxes WHERE replaced_by_id=NEW.id))) OR current_setting('app.location_change_authorized',true) IS DISTINCT FROM 'authorized'
           OR nullif(btrim(current_setting('app.change_reason',true)),'') IS NULL THEN
            RAISE EXCEPTION 'Use the box placement command and give a reason' USING ERRCODE='23514';
        END IF;
        PERFORM public.check_placement_sites(ARRAY[OLD.current_space_id,OLD.assigned_space_id,
             NEW.current_space_id,NEW.assigned_space_id],
             CASE WHEN OLD.current_space_id IS NULL OR NEW.current_space_id IS NULL THEN OLD.site_id END);
        IF OLD.current_space_id IS DISTINCT FROM NEW.current_space_id THEN
            PERFORM public.check_physical_destination(NEW.current_space_id,OLD.assigned_space_id,true,true);
        END IF;
        IF OLD.assigned_space_id IS DISTINCT FROM NEW.assigned_space_id THEN
            PERFORM public.check_physical_destination(NEW.assigned_space_id,NULL,false,true);
        END IF;
        IF current_setting('app.bulk_storage',true) IS DISTINCT FROM 'authorized' AND
           EXISTS(SELECT FROM public.spaces s JOIN public.physical_boxes other
            ON other.id<>NEW.id AND (other.current_space_id=s.id OR other.assigned_space_id=s.id)
            WHERE s.space_type='slot' AND s.id IN (NEW.current_space_id,NEW.assigned_space_id)) THEN
            RAISE EXCEPTION 'The slot is occupied or reserved' USING ERRCODE='23514';
        END IF;
        NEW.version:=OLD.version+1;
        RETURN NEW;
    END IF;
    PERFORM pg_advisory_xact_lock_shared(1163021645,1);
    PERFORM id FROM public.spaces WHERE id=site_key FOR UPDATE;
    IF NOT public.space_site_access(site_key,'spaces.administer') THEN
        RAISE EXCEPTION 'Site administration required' USING ERRCODE='42501';
    END IF;
    IF TG_OP='DELETE' THEN
        IF OLD.current_space_id IS NOT NULL OR OLD.assigned_space_id IS NOT NULL OR EXISTS(
            SELECT FROM public.aggregations a WHERE a.current_box_id=OLD.id OR a.assigned_box_id=OLD.id) THEN
            RAISE EXCEPTION 'Remove the placement before deleting the box' USING ERRCODE='23514';
        END IF;
        RETURN OLD;
    END IF;
    IF NEW.replaced_by_id IS NOT NULL OR NEW.current_space_id IS NOT NULL OR NEW.assigned_space_id IS NOT NULL THEN
        RAISE EXCEPTION 'Registration does not set a box location' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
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
    public.physical_current_address(resource.current_space_id,resource.current_box_id) AS current_location,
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

CREATE OR REPLACE FUNCTION public.physical_request_binding(p_id bigint)
RETURNS TABLE(unit_id bigint,site_id bigint,current_id bigint,loan_days integer)
LANGUAGE sql STABLE AS $$
    WITH RECURSIVE unit AS (
        SELECT a.id,a.parent_aggregation_id,a.medium,a.current_space_id,a.assigned_space_id,a.current_box_id,0 AS depth
        FROM public.aggregations a WHERE a.id=p_id AND a.medium IN ('physical','mixed')
          AND a.disposition_status<>10 AND disposition_private.physical_item_remaining('aggregations',a.id)
        UNION ALL SELECT a.id,a.parent_aggregation_id,a.medium,a.current_space_id,a.assigned_space_id,a.current_box_id,u.depth+1
        FROM unit u JOIN public.aggregations a ON a.id=u.parent_aggregation_id
        WHERE NOT (u.medium IN ('physical','mixed') AND num_nonnulls(u.current_space_id,u.assigned_space_id,u.current_box_id)>0)
    )
    SELECT u.id,s.site_id,loc.current_id,st.loan_days FROM unit u
    CROSS JOIN LATERAL public.physical_location_ids(p_id) loc
    JOIN public.spaces s ON s.id=CASE WHEN loc.current_id>0 THEN loc.current_id ELSE loc.assigned_id END
    JOIN public.space_sites st ON st.id=s.site_id AND st.publication='published'
    WHERE u.medium IN ('physical','mixed') AND num_nonnulls(u.current_space_id,u.assigned_space_id,u.current_box_id)>0
      AND disposition_private.physical_item_remaining('aggregations',u.id)
$$;

INSERT INTO public.schema_migrations(version) VALUES ('148_transport_box_packing');
COMMIT;
