BEGIN;

CREATE TABLE public.space_operations (
    id uuid PRIMARY KEY,
    kind text NOT NULL DEFAULT 'wizard' CHECK (kind IN ('wizard','export','import')),
    site_id bigint REFERENCES public.space_sites(id) ON DELETE CASCADE,
    CHECK (kind='import' OR site_id IS NOT NULL),
    requested_by bigint NOT NULL REFERENCES public.users(id),
    request_id uuid,
    source text NOT NULL,
    site_version integer,
    inputs jsonb NOT NULL,
    total numeric NOT NULL DEFAULT 0 CHECK (total>=0),
    processed numeric NOT NULL DEFAULT 0 CHECK (processed BETWEEN 0 AND total),
    level text,
    state text NOT NULL DEFAULT 'queued' CHECK (state IN ('queued','running','succeeded','failed')),
    error_code text,
    requested_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    finished_at timestamptz,
    notice_due timestamptz,
    CHECK ((state IN ('queued','running')) = (finished_at IS NULL))
);
CREATE UNIQUE INDEX one_pending_wizard_per_site ON public.space_operations(site_id)
    WHERE kind='wizard' AND state IN ('queued','running');
CREATE INDEX wizard_by_site ON public.space_operations(site_id,requested_at DESC,id DESC);
CREATE INDEX wizard_pending_work ON public.space_operations(requested_at,id)
    WHERE state IN ('queued','running');
CREATE INDEX wizard_pending_notice ON public.space_operations(notice_due,id)
    WHERE notice_due IS NOT NULL;

CREATE INDEX transfers_by_user ON public.space_operations(requested_by,requested_at DESC,id DESC)
    WHERE kind IN ('export','import');
CREATE TABLE public.space_transfer_progress (
    operation_id uuid PRIMARY KEY REFERENCES public.space_operations(id) ON DELETE CASCADE,
    processed bigint NOT NULL,
    total bigint NOT NULL CHECK (processed BETWEEN 0 AND total)
);
CREATE TABLE public.space_transfer_chunks (
    operation_id uuid NOT NULL REFERENCES public.space_operations(id) ON DELETE CASCADE,
    part integer NOT NULL,
    content bytea NOT NULL,
    PRIMARY KEY(operation_id,part)
);

-- Resolve each parent address once for the statement. Keep one event for each space.
CREATE FUNCTION public.record_inserted_spaces() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    WITH RECURSIVE path(root,ancestor,address) AS (
        SELECT DISTINCT parent_id,parent_id,''::text FROM inserted WHERE parent_id IS NOT NULL
        UNION ALL
        SELECT path.root,s.parent_id,s.code || '/' || path.address
        FROM path JOIN public.spaces s ON s.id=path.ancestor
    ), snapshots AS MATERIALIZED (
        SELECT i.id,to_jsonb(i) || CASE WHEN i.id>0
            THEN jsonb_build_object('full_address',coalesce(p.address,'') || i.code)
            ELSE '{}'::jsonb END AS snapshot
        FROM inserted i LEFT JOIN path p ON p.root=i.parent_id AND p.ancestor IS NULL
    )
    INSERT INTO public.event_history(entity_type,entity_id,operation,after_state,actor_user_id,
        actor_type,source,request_id,correlation_id,reason,metadata,changed_fields)
    SELECT 'space',id,'CREATE',snapshot,public.current_user_id(),
        coalesce(nullif(current_setting('app.actor_type',true),''),'automated_process'),
        coalesce(nullif(current_setting('app.event_source',true),''),'database'),
        nullif(current_setting('app.request_id',true),'')::uuid,
        nullif(current_setting('app.correlation_id',true),'')::uuid,
        nullif(current_setting('app.change_reason',true),''),'{}'::jsonb,
        ARRAY(SELECT key FROM jsonb_object_keys(snapshot) key ORDER BY key)
    FROM snapshots ORDER BY id;
    RETURN NULL;
END $$;

DROP TRIGGER space_history ON public.spaces;
CREATE TRIGGER space_history AFTER DELETE OR UPDATE ON public.spaces
    FOR EACH ROW EXECUTE FUNCTION public.record_space_history('space');
CREATE TRIGGER space_creation_history AFTER INSERT ON public.spaces
    REFERENCING NEW TABLE AS inserted FOR EACH STATEMENT EXECUTE FUNCTION public.record_inserted_spaces();

INSERT INTO public.schema_migrations(version) VALUES ('151_space_wizard_operations');
COMMIT;
