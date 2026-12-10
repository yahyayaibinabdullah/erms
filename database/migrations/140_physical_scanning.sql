BEGIN;

CREATE TABLE public.physical_scan_labels (
    identifier uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    kind text NOT NULL CHECK (kind IN ('space','aggregation','box','worker')),
    entity_id bigint NOT NULL CHECK (entity_id>0),
    retired_at timestamptz
);
CREATE UNIQUE INDEX physical_active_label ON public.physical_scan_labels(kind,entity_id) WHERE retired_at IS NULL;
CREATE INDEX physical_label_identity ON public.physical_scan_labels(kind,entity_id);

CREATE FUNCTION public.protect_scan_label() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='UPDATE' AND OLD.retired_at IS NULL AND NEW.retired_at IS NOT NULL
       AND (NEW.identifier,NEW.kind,NEW.entity_id)=(OLD.identifier,OLD.kind,OLD.entity_id) THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'A scan identifier cannot be reused' USING ERRCODE='23514';
END $$;
CREATE TRIGGER protect_scan_label BEFORE UPDATE OR DELETE ON public.physical_scan_labels
    FOR EACH ROW EXECUTE FUNCTION public.protect_scan_label();

CREATE TABLE public.physical_scan_sessions (
    id uuid PRIMARY KEY,
    actor_id bigint NOT NULL REFERENCES public.users(id),
    site_id bigint NOT NULL,
    action text NOT NULL CHECK (action IN ('inventory','move','replace','reprint')),
    mode text NOT NULL CHECK (mode IN ('move','home','relocate')),
    subtree boolean NOT NULL,
    step text NOT NULL CHECK (step IN ('space','items','old_box','new_box','badge','review','done','cancelled')),
    space_id bigint,
    old_box_id bigint,
    new_box_id bigint,
    verified_worker_id bigint REFERENCES public.users(id),
    CHECK (verified_worker_id=actor_id),
    space_label uuid REFERENCES public.physical_scan_labels(identifier),
    badge_label uuid REFERENCES public.physical_scan_labels(identifier),
    manifest_version text,
    limited boolean NOT NULL DEFAULT false,
    incomplete boolean NOT NULL DEFAULT false,
    manifest_changed boolean NOT NULL DEFAULT false,
    unresolved integer NOT NULL DEFAULT 0,
    version integer NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    confirmation_key uuid,
    confirmation_digest text
);
CREATE INDEX physical_scan_recovery ON public.physical_scan_sessions(actor_id,site_id,created_at DESC);
CREATE INDEX physical_inventory_completed ON public.physical_scan_sessions(space_id,completed_at DESC)
    WHERE action='inventory' AND step='done' AND NOT incomplete AND NOT limited AND NOT manifest_changed;

CREATE TABLE public.physical_scan_items (
    session_id uuid NOT NULL REFERENCES public.physical_scan_sessions(id),
    kind text NOT NULL CHECK (kind IN ('space','aggregation','box')),
    entity_id bigint NOT NULL,
    expected boolean NOT NULL DEFAULT false,
    expected_space_id bigint,
    expected_address text,
    observed_address text,
    observed_space_id bigint,
    identifier uuid REFERENCES public.physical_scan_labels(identifier),
    observed_at timestamptz,
    recorded_at timestamptz,
    destination_id bigint,
    destination_label uuid REFERENCES public.physical_scan_labels(identifier),
    group_box_id bigint,
    outcome text CHECK (outcome IN ('found','unscanned','elsewhere','unresolved')),
    PRIMARY KEY(session_id,kind,entity_id)
);
CREATE INDEX physical_scan_item_identity ON public.physical_scan_items(entity_id) WHERE kind='aggregation';
CREATE FUNCTION public.remove_destroyed_scan_details() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.resource_kind='aggregation' THEN
        DELETE FROM public.physical_scan_items WHERE kind='aggregation' AND entity_id=NEW.resource_id;
        UPDATE public.physical_scan_labels SET retired_at=now()
            WHERE kind='aggregation' AND entity_id=NEW.resource_id AND retired_at IS NULL;
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER physical_scan_retention AFTER INSERT ON public.disposition_retained_records
    FOR EACH ROW EXECUTE FUNCTION public.remove_destroyed_scan_details();

CREATE FUNCTION public.attribute_physical_scan() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE session_key uuid:=nullif(current_setting('app.physical_scan_session',true),'')::uuid;
DECLARE worker bigint;
DECLARE observation timestamptz;
BEGIN
    IF session_key IS NOT NULL THEN
        SELECT verified_worker_id INTO worker FROM public.physical_scan_sessions
            WHERE id=session_key AND actor_id=public.current_user_id();
        SELECT observed_at INTO observation FROM public.physical_scan_items WHERE session_id=session_key
            AND kind=CASE NEW.entity_type WHEN 'physical_box' THEN 'box' ELSE NEW.entity_type END
            AND entity_id=NEW.entity_id;
        NEW.metadata:=coalesce(NEW.metadata,'{}')||jsonb_strip_nulls(jsonb_build_object(
            'scan_session_id',session_key,'verified_worker_id',worker,'observed_at',observation,
            'scan_action',coalesce(nullif(current_setting('app.scan_action',true),''),
                (SELECT action FROM public.physical_scan_sessions WHERE id=session_key))));
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER physical_scan_attribution BEFORE INSERT ON public.event_history
    FOR EACH ROW WHEN (nullif(current_setting('app.physical_scan_session',true),'') IS NOT NULL)
    EXECUTE FUNCTION public.attribute_physical_scan();

INSERT INTO public.schema_migrations(version) VALUES ('140_physical_scanning');

-- Keep labels for removed spaces, discarded boxes, and replacement boxes out of circulation.
CREATE FUNCTION public.retire_storage_label() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    UPDATE public.physical_scan_labels SET retired_at=clock_timestamp()
        WHERE kind=TG_ARGV[0] AND entity_id=OLD.id AND retired_at IS NULL;
    RETURN NULL;
END $$;
CREATE TRIGGER retire_worker_badge AFTER DELETE ON public.users FOR EACH ROW
    EXECUTE FUNCTION public.retire_storage_label('worker');
CREATE TRIGGER retire_aggregation_label AFTER DELETE ON public.aggregations FOR EACH ROW
    EXECUTE FUNCTION public.retire_storage_label('aggregation');
CREATE TRIGGER retire_space_label AFTER DELETE ON public.spaces FOR EACH ROW
    EXECUTE FUNCTION public.retire_storage_label('space');
CREATE TRIGGER retire_box_label AFTER DELETE ON public.physical_boxes FOR EACH ROW
    EXECUTE FUNCTION public.retire_storage_label('box');
CREATE TRIGGER retire_replaced_box_label AFTER UPDATE OF replaced_by_id ON public.physical_boxes
    FOR EACH ROW WHEN (OLD.replaced_by_id IS NULL AND NEW.replaced_by_id IS NOT NULL)
    EXECUTE FUNCTION public.retire_storage_label('box');


-- Keep a completed survey unchanged. Final destruction can remove only its own item.
CREATE FUNCTION public.protect_scan_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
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
        IF EXISTS (SELECT FROM public.physical_scan_sessions WHERE id=key AND step IN ('done','cancelled')) THEN
            RAISE EXCEPTION 'The scan session is closed' USING ERRCODE='23514';
        END IF;
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER protect_scan_sessions BEFORE UPDATE OR DELETE ON public.physical_scan_sessions
    FOR EACH ROW EXECUTE FUNCTION public.protect_scan_evidence();
CREATE TRIGGER protect_scan_items BEFORE INSERT OR UPDATE OR DELETE ON public.physical_scan_items
    FOR EACH ROW EXECUTE FUNCTION public.protect_scan_evidence();

COMMIT;
