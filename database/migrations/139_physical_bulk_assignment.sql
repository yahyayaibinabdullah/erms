BEGIN;

ALTER TABLE public.physical_boxes ADD COLUMN replaced_by_id bigint UNIQUE REFERENCES public.physical_boxes(id),
    ADD CHECK (replaced_by_id <> id),
    ADD CHECK (replaced_by_id IS NULL OR (current_space_id IS NULL AND assigned_space_id IS NULL));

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
                  AND b.replaced_by_id IS NULL AND b.current_space_id IS NULL AND b.assigned_space_id IS NULL)) THEN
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
             CASE WHEN OLD.current_space_id IS NULL AND OLD.assigned_space_id IS NULL THEN OLD.site_id END);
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
        IF OLD.current_space_id IS NOT NULL OR OLD.assigned_space_id IS NOT NULL THEN
            RAISE EXCEPTION 'Remove the placement before deleting the box' USING ERRCODE='23514';
        END IF;
        RETURN OLD;
    END IF;
    IF NEW.replaced_by_id IS NOT NULL OR NEW.current_space_id IS NOT NULL OR NEW.assigned_space_id IS NOT NULL THEN
        RAISE EXCEPTION 'Registration does not set a box location' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;

CREATE FUNCTION public.check_retired_box_members() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT FROM public.aggregations WHERE current_box_id=NEW.id OR assigned_box_id=NEW.id) THEN
        RAISE EXCEPTION 'Transfer all box memberships before retirement' USING ERRCODE='23514';
    END IF;
    RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER retired_box_members AFTER UPDATE OF replaced_by_id ON public.physical_boxes
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.replaced_by_id IS NOT NULL)
    EXECUTE FUNCTION public.check_retired_box_members();

CREATE FUNCTION public.check_final_slot_claim() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT s.id FROM public.spaces s JOIN public.physical_boxes b
          ON b.current_space_id=s.id OR b.assigned_space_id=s.id
          WHERE s.space_type='slot' AND s.id IN (NEW.current_space_id,NEW.assigned_space_id)
          GROUP BY s.id HAVING count(*)>1) THEN
        RAISE EXCEPTION 'The slot is occupied or reserved' USING ERRCODE='23514';
    END IF;
    RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER final_slot_claim AFTER UPDATE OF current_space_id,assigned_space_id ON public.physical_boxes
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.check_final_slot_claim();

CREATE OR REPLACE FUNCTION public.record_space_history() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    previous jsonb;
    following jsonb;
BEGIN
    IF TG_OP<>'INSERT' THEN previous:=public.space_history_snapshot(TG_ARGV[0],to_jsonb(OLD)); END IF;
    IF TG_OP<>'DELETE' THEN following:=public.space_history_snapshot(TG_ARGV[0],to_jsonb(NEW)); END IF;
    IF TG_ARGV[0]='physical_box' AND TG_OP='UPDATE' THEN
        IF following->>'replaced_by_id' IS NOT NULL THEN
            following:=following||jsonb_build_object('replacement_code',
                (SELECT code FROM public.physical_boxes WHERE id=(following->>'replaced_by_id')::bigint));
        ELSIF coalesce(current_setting('app.replacement_box',true),'')=NEW.id::text THEN
            SELECT following||jsonb_build_object('replaces_id',b.id,'previous_box_code',b.code)
                INTO following FROM public.physical_boxes b WHERE b.replaced_by_id=NEW.id;
        END IF;
    END IF;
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
        CASE WHEN TG_ARGV[0]='physical_box' AND TG_OP='UPDATE'
            AND coalesce(current_setting('app.replacement_box',true),'')<>NEW.id::text AND NOT EXISTS (
              SELECT FROM public.aggregations a WHERE a.current_box_id=NEW.id OR a.assigned_box_id=NEW.id)
            THEN jsonb_strip_nulls(jsonb_build_object('movement_reason',nullif(current_setting('app.change_reason',true),'')))
            ELSE '{}'::jsonb END,
        ARRAY(SELECT key FROM jsonb_object_keys(coalesce(previous,'{}')||coalesce(following,'{}')) key
              WHERE previous->key IS DISTINCT FROM following->key ORDER BY key));
    RETURN NULL;
END $$;
-- Assign larger and more restricted loads first. Try another placement if a later load cannot fit.
CREATE FUNCTION public.physical_pack_bins(loads integer[], required_levels integer[], ceilings integer[],
    remaining integer[], used boolean[], item integer DEFAULT 1)
RETURNS integer[] LANGUAGE plpgsql IMMUTABLE STRICT AS $$
DECLARE
    place integer;
    next_remaining integer[];
    next_used boolean[];
    state text;
    tried text[] := '{}';
    rest integer[];
BEGIN
    IF item>cardinality(loads) THEN
        IF false=ANY(used) THEN RETURN NULL; END IF;
        RETURN '{}'::integer[];
    END IF;
    IF cardinality(array_positions(used,false))>cardinality(loads)-item+1 THEN RETURN NULL; END IF;
    FOR place IN 1..cardinality(ceilings) LOOP
        IF loads[item]>remaining[place] OR required_levels[item]>ceilings[place] THEN CONTINUE; END IF;
        state:=concat_ws('/',remaining[place],ceilings[place],used[place]);
        IF state=ANY(tried) THEN CONTINUE; END IF;
        tried:=array_append(tried,state);
        next_remaining:=remaining;
        next_used:=used;
        next_remaining[place]:=remaining[place]-loads[item];
        next_used[place]:=true;
        rest:=public.physical_pack_bins(loads,required_levels,ceilings,next_remaining,next_used,item+1);
        IF rest IS NOT NULL THEN RETURN place||rest; END IF;
    END LOOP;
    RETURN NULL;
END $$;

CREATE FUNCTION public.physical_pack_run(loads integer[], required_levels integer[], ceilings integer[], capacity integer)
RETURNS integer[] LANGUAGE plpgsql IMMUTABLE STRICT AS $$
DECLARE
    width integer;
    minimum integer;
    answer integer[];
BEGIN
    IF capacity<1 OR cardinality(loads)=0 THEN RETURN NULL; END IF;
    SELECT greatest(1,ceil(sum(n)::numeric/capacity)::integer) INTO minimum FROM unnest(loads) n;
    FOR width IN minimum..least(cardinality(loads),cardinality(ceilings)) LOOP
        IF (SELECT max(n) FROM unnest(required_levels) n)>(SELECT max(n) FROM unnest(ceilings[1:width]) n) THEN CONTINUE; END IF;
        answer:=public.physical_pack_bins(loads,required_levels,ceilings[1:width],array_fill(capacity,ARRAY[width]),
                                          array_fill(false,ARRAY[width]));
        IF answer IS NOT NULL THEN RETURN answer; END IF;
    END LOOP;
    RETURN NULL;
END $$;

INSERT INTO public.schema_migrations(version) VALUES ('139_physical_bulk_assignment');
COMMIT;
