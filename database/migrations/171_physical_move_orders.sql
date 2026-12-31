-- An order holds resources between transactions. A draft holds nothing.
BEGIN;
SET LOCAL lock_timeout = '5s';

CREATE TABLE public.physical_move_orders (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    planner_id bigint NOT NULL REFERENCES public.users(id),
    worker_id bigint NOT NULL REFERENCES public.users(id),
    state text NOT NULL CHECK (state IN ('draft','released','active','paused','complete','cancelled','expired')),
    version integer NOT NULL DEFAULT 1,
    revision integer NOT NULL DEFAULT 1,
    updated_at timestamptz NOT NULL DEFAULT now(),
    trip_size integer NOT NULL CHECK (trip_size BETWEEN 1 AND 100),
    issued integer[] NOT NULL DEFAULT '{}',
    spaces bigint[] NOT NULL,
    units bigint[] NOT NULL,
    boxes bigint[] NOT NULL,
    proposal jsonb NOT NULL,
    lines jsonb NOT NULL CHECK (jsonb_array_length(lines) BETWEEN 1 AND 100),
    route text NOT NULL,
    terms text NOT NULL
);
CREATE INDEX move_order_latest ON public.physical_move_orders(updated_at DESC,id DESC);
CREATE INDEX move_order_worker ON public.physical_move_orders(worker_id,updated_at DESC,id DESC);
CREATE INDEX move_order_spaces ON public.physical_move_orders USING gin(spaces);
CREATE INDEX move_order_boxes ON public.physical_move_orders USING gin(boxes);

CREATE TABLE public.physical_move_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id bigint NOT NULL REFERENCES public.physical_move_orders(id),
    actor_id bigint NOT NULL DEFAULT public.current_user_id() REFERENCES public.users(id),
    worker_id bigint NOT NULL REFERENCES public.users(id),
    command_id uuid NOT NULL,
    occurred_at timestamptz NOT NULL DEFAULT now(),
    revision integer NOT NULL,
    action text NOT NULL,
    evidence jsonb NOT NULL,
    UNIQUE(actor_id,command_id)
);
CREATE INDEX move_history ON public.physical_move_events(order_id,id DESC);

CREATE TABLE public.physical_move_holds (
    kind text NOT NULL CHECK (kind IN ('aggregation','box')),
    item_id bigint NOT NULL,
    order_id bigint NOT NULL REFERENCES public.physical_move_orders(id),
    line integer NOT NULL,
    destination bigint REFERENCES public.spaces(id),
    exclusive boolean NOT NULL,
    transit boolean NOT NULL DEFAULT false,
    PRIMARY KEY(kind,item_id)
);
CREATE INDEX move_held_destination ON public.physical_move_holds(destination,order_id);
CREATE INDEX move_held_line ON public.physical_move_holds(order_id,line);
REVOKE ALL ON public.physical_move_orders, public.physical_move_events, public.physical_move_holds FROM PUBLIC;

CREATE FUNCTION public.move_history_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Move history is permanent' USING ERRCODE='23514';
END $$;
CREATE TRIGGER immutable_move_history BEFORE UPDATE OR DELETE ON public.physical_move_events
    FOR EACH ROW EXECUTE FUNCTION public.move_history_guard();

-- Count a returning member only once. Store only active claims in the working set.
CREATE VIEW public.physical_incoming AS
    SELECT z.id,z.exclusive,CASE WHEN z.exclusive OR z.ids IS NULL THEN 0
        ELSE cardinality(z.ids)-(SELECT count(*) FROM public.physical_space_claims(z.id) x
        WHERE x.aggregation_id=ANY(z.ids)) END AS demand
    FROM (SELECT destination AS id,bool_or(exclusive) AS exclusive,
        array_agg(item_id) FILTER (WHERE kind='aggregation') AS ids FROM public.physical_move_holds
        WHERE destination IS NOT NULL GROUP BY destination) z;

CREATE FUNCTION public.guard_move_resources() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    active_order bigint := nullif(current_setting('app.move_order',true),'')::bigint;
    containers bigint[];
    identities bigint[];
    places bigint[];
BEGIN
    IF TG_TABLE_NAME='physical_boxes' THEN
        containers:=ARRAY[OLD.id];
        IF TG_OP='UPDATE' THEN
            places:=ARRAY[CASE WHEN OLD.current_space_id IS DISTINCT FROM NEW.current_space_id THEN NEW.current_space_id END,
                CASE WHEN OLD.assigned_space_id IS DISTINCT FROM NEW.assigned_space_id THEN NEW.assigned_space_id END];
        END IF;
    ELSIF TG_TABLE_NAME='aggregations' THEN
        identities:=ARRAY[OLD.id,NEW.id,OLD.parent_aggregation_id,NEW.parent_aggregation_id];
        containers:=ARRAY[OLD.current_box_id,OLD.assigned_box_id,NEW.current_box_id,NEW.assigned_box_id];
        places:=ARRAY[CASE WHEN OLD.current_space_id IS DISTINCT FROM NEW.current_space_id THEN NEW.current_space_id END,
            CASE WHEN OLD.assigned_space_id IS DISTINCT FROM NEW.assigned_space_id THEN NEW.assigned_space_id END];
    ELSIF TG_TABLE_NAME='physical_custody' THEN
        identities:=ARRAY[NEW.aggregation_id];
    ELSE
        identities:=ARRAY[OLD.aggregation_id,NEW.aggregation_id];
    END IF;
    IF EXISTS(SELECT FROM public.physical_move_holds h WHERE h.order_id IS DISTINCT FROM active_order
        AND ((h.kind='box' AND h.item_id=ANY(containers)) OR (h.kind='aggregation' AND h.item_id=ANY(identities))
            OR (h.exclusive AND h.destination=ANY(places)))) THEN
        RAISE EXCEPTION 'An active move order protects this item or destination' USING ERRCODE='23514';
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER check_order_box AFTER DELETE OR UPDATE OF current_space_id,assigned_space_id,replaced_by_id
    ON public.physical_boxes FOR EACH ROW EXECUTE FUNCTION public.guard_move_resources();
CREATE TRIGGER check_order_member AFTER INSERT OR DELETE OR UPDATE OF current_space_id,assigned_space_id,
    current_box_id,assigned_box_id,parent_aggregation_id,security_level_id,medium,disposition_status
    ON public.aggregations FOR EACH ROW EXECUTE FUNCTION public.guard_move_resources();
CREATE TRIGGER check_order_record AFTER INSERT OR DELETE OR UPDATE OF aggregation_id,security_level_id,medium
    ON public.records FOR EACH ROW EXECUTE FUNCTION public.guard_move_resources();
CREATE TRIGGER check_order_custody AFTER INSERT ON public.physical_custody
    FOR EACH ROW EXECUTE FUNCTION public.guard_move_resources();

CREATE FUNCTION public.guard_move_path() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS(SELECT FROM public.physical_move_orders
        WHERE state IN ('released','active','paused') AND spaces @> ARRAY[OLD.id]) THEN
        RAISE EXCEPTION 'An active move order protects this item or destination' USING ERRCODE='23514';
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER check_move_path AFTER DELETE OR UPDATE OF parent_id,code,storage_order,deactivated,security_level_id,hierarchy_id
    ON public.spaces FOR EACH ROW EXECUTE FUNCTION public.guard_move_path();
CREATE TRIGGER check_move_site AFTER DELETE OR UPDATE OF box_usage,box_limit,terminal_limit,publication
    ON public.space_sites FOR EACH ROW EXECUTE FUNCTION public.guard_move_path();

-- Transit is an effective state. Never write a fictitious storage space.
CREATE OR REPLACE FUNCTION public.application_setting_value_valid(p_key text, p_value jsonb, p_secret bytea) RETURNS boolean
    LANGUAGE sql STABLE
    AS $_$
 SELECT COALESCE(CASE p_key
 WHEN 'WORKING_DAYS' THEN p_secret IS NULL AND CASE WHEN jsonb_typeof(p_value)='array' THEN
      jsonb_array_length(p_value) BETWEEN 1 AND 7 AND
      (SELECT count(DISTINCT d)=jsonb_array_length(p_value) AND bool_and(d::text ~ '^[1-7]$')
       FROM jsonb_array_elements(p_value) d) ELSE false END
 WHEN 'WORKING_START_HOUR' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 0 AND 23)
 WHEN 'WORKING_END_HOUR' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 24)
 WHEN 'MOVE_REVIEW_HOURS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 2147483647)
 WHEN 'ACK_REMINDER_HOURS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 8759)
 WHEN 'ACK_ADMIN_DAYS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 364)
 WHEN 'ACK_MANAGER_DAYS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 2 AND 365)
 WHEN 'DEFAULT_WORKING_TIMEZONE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]' AND EXISTS(SELECT 1 FROM pg_timezone_names WHERE name=p_value#>>'{}'))
 WHEN 'DEFAULT_ROOT_AGGREGATION_MEDIUM' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]' AND (p_value#>>'{}') IN ('digital','physical','mixed'))
 WHEN 'REVIEW_WARNING_WINDOW_DAYS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 0 AND 9223372036854775807)
 WHEN 'MAX_UPLOAD_SIZE_BYTES' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'SITE_EXPORT_DOWNLOAD_PERIOD_HOURS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND ((DATE '9999-12-30' - CURRENT_DATE)::bigint * 24))
 WHEN 'CONTENT_SEGMENT_SIZE_BYTES' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 67108864)
 WHEN 'CONTENT_SEGMENT_CHECKSUMS_ENABLED' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='boolean')
 WHEN 'CONTENT_UPLOAD_SESSION_TTL_SECONDS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'CONTENT_CLEANUP_INTERVAL_SECONDS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'DOCUMENT_CONVERSION_TIMEOUT_SECONDS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'MAX_RENDITION_SIZE_BYTES' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'AUTH_SESSION_IDLE_MINUTES' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'AUTH_SESSION_ABSOLUTE_HOURS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'AUTH_LOCKOUT_ATTEMPTS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'AUTH_LOCKOUT_MINUTES' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'AUTH_PASSWORD_MIN_LENGTH' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 8 AND 9223372036854775807)
 WHEN 'AUTH_SESSION_RETENTION_DAYS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 0 AND 9223372036854775807)
 WHEN 'AUTH_SESSION_CLEANUP_INTERVAL_SECONDS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'AUTH_SESSION_CLEANUP_BATCH_SIZE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'DASHBOARD_FAVOURITE_ITEM_LIMIT' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'DASHBOARD_RECENT_ITEM_LIMIT' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'DASHBOARD_RECENT_DAYS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'DASHBOARD_REVIEW_PREVIEW_LIMIT' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'CLASSIFICATION_RECENT_SELECTION_LIMIT' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'USER_DETAILS_SESSION_LIMIT' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'CHILD_AGGREGATION_PAGE_SIZE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 100)
 WHEN 'CONTAINED_RECORD_PAGE_SIZE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 100)
 WHEN 'SEARCH_RESULTS_PAGE_SIZE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 100)
 WHEN 'MESSAGES_PAGE_SIZE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 50)
 WHEN 'FULL_TEXT_SEARCH_ENABLED' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='boolean')
 WHEN 'CONTENT_INDEXING_SCHEDULING_ENABLED' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='boolean')
 WHEN 'CONTENT_INDEXING_HISTORY_RETENTION_DAYS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 0 AND 9223372036854775807)
 WHEN 'CONTENT_INDEXING_CLEANUP_INTERVAL_SECONDS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'CONTENT_INDEXING_CLEANUP_BATCH_SIZE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'TEXT_INDEXER_CREDENTIAL_HISTORY_RETENTION_DAYS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 0 AND 9223372036854775807)
 WHEN 'TEXT_INDEXER_RATE_LIMIT_PER_MINUTE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'SEARCH_RATE_LIMIT_PER_MINUTE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'MANUAL_REINDEX_RATE_LIMIT_PER_MINUTE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'AUDIT_TRAIL_SEARCH_RESULT_LIMIT' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'SEARCH_RESULT_LIMIT' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 5000)
 WHEN 'GLOBAL_SEARCH_CACHE_IDLE_MINUTES' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'GLOBAL_SEARCH_CACHE_CLEANUP_INTERVAL_SECONDS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'GLOBAL_SEARCH_CACHE_CLEANUP_BATCH_SIZE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'DISPOSITION_DESTRUCTION_REVIEW_ROUTE' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]' AND (p_value#>>'{}') IN ('standard','simplified','records_manager_only'))
 WHEN 'DISPOSITION_CLASSIFICATION_SCHEME_ID' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)))
 WHEN 'DISPOSITION_UPLOADED_EVIDENCE_CLASSIFICATION_ID' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)))
 WHEN 'DISPOSITION_GENERATED_REPORTS_CLASSIFICATION_ID' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)))
 WHEN 'DISPOSITION_EXTERNAL_AUTHORITY_NAME' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]')
 WHEN 'DISPOSITION_EXTERNAL_AUTHORITY_EMAIL' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]' AND (p_value#>>'{}') ~ '^[^[:space:]@]+@[^[:space:]@]+$')))
 WHEN 'DISPOSITION_DESTRUCTION_REMINDER_MONTHS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'SMTP_HOST' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]')))
 WHEN 'SMTP_PORT' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 65535)))
 WHEN 'SMTP_SECURITY' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]' AND (p_value#>>'{}') IN ('starttls','implicit_tls'))))
 WHEN 'SMTP_AUTH_ENABLED' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='boolean')))
 WHEN 'SMTP_USERNAME' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]')))
 WHEN 'SMTP_PASSWORD' THEN p_value='null'::jsonb AND (p_secret IS NULL OR convert_from(p_secret,'UTF8') ~ '^fernet:v1:[A-Za-z0-9_=-]+$')
 WHEN 'SMTP_SENDER_EMAIL' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]' AND (p_value#>>'{}') ~ '^[^[:space:]@]+@[^[:space:]@]+$')))
 WHEN 'SMTP_SENDER_NAME' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]')))
 WHEN 'SMTP_REPLY_TO_EMAIL' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]' AND (p_value#>>'{}') ~ '^[^[:space:]@]+@[^[:space:]@]+$')))
 WHEN 'SMTP_TIMEOUT_SECONDS' THEN p_secret IS NULL AND (jsonb_typeof(p_value)='number' AND p_value::text ~ '^[0-9]+$' AND (p_value#>>'{}')::numeric BETWEEN 1 AND 9223372036854775807)
 WHEN 'DISPOSITION_RECORDS_UNIT_EMAIL' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]' AND (p_value#>>'{}') ~ '^[^[:space:]@]+@[^[:space:]@]+$')))
 WHEN 'DISPOSITION_RECORDS_UNIT_PHONE' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]')))
 WHEN 'DISPOSITION_ORGANIZATION_NAME' THEN p_secret IS NULL AND ((p_value='null'::jsonb OR (jsonb_typeof(p_value)='string' AND btrim(p_value#>>'{}')<>'' AND (p_value#>>'{}') !~ E'[\r\n]')))
 WHEN 'DISPOSITION_REQUEST_LANGUAGE' THEN p_secret IS NULL AND jsonb_typeof(p_value)='string' AND p_value#>>'{}' IN ('manager_preference','arabic_first_bilingual')
 ELSE false END,false)
$_$;

CREATE OR REPLACE FUNCTION public.physical_location_address(p_space bigint) RETURNS text LANGUAGE sql STABLE STRICT AS $$
    SELECT CASE p_space WHEN -4 THEN 'In storage transit' WHEN -2 THEN 'Missing' WHEN -3 THEN 'Outside registered spaces'
           ELSE public.space_full_address(p_space) END
$$;

CREATE OR REPLACE FUNCTION public.physical_readable_space(p_space bigint) RETURNS bigint LANGUAGE sql STABLE STRICT AS $$
    SELECT CASE WHEN p_space IN (-2,-3,-4) OR EXISTS(SELECT FROM public.spaces s
        WHERE s.id=p_space AND public.physical_site_readable(s.site_id)) THEN p_space END
$$;

CREATE OR REPLACE FUNCTION public.physical_location_ids(p_id bigint)
RETURNS TABLE(current_id bigint,assigned_id bigint,current_source bigint,assigned_source bigint)
LANGUAGE sql STABLE AS $$
    WITH RECURSIVE parents AS (
        SELECT a.id,a.parent_aggregation_id,CASE WHEN h.transit THEN -4 ELSE a.current_space_id END AS current_space_id,
            a.assigned_space_id,a.current_box_id,0 AS depth FROM public.aggregations a
            LEFT JOIN public.physical_move_holds h ON h.kind='aggregation' AND h.item_id=a.id WHERE a.id=p_id
          AND disposition_private.physical_item_remaining('aggregations',id)
        UNION ALL SELECT a.id,a.parent_aggregation_id,CASE WHEN h.transit THEN -4 ELSE a.current_space_id END,a.assigned_space_id,a.current_box_id,p.depth+1
        FROM parents p JOIN public.aggregations a ON a.id=p.parent_aggregation_id LEFT JOIN public.physical_move_holds h ON h.kind='aggregation' AND h.item_id=a.id
    ) SELECT (array_agg(current_space_id ORDER BY depth) FILTER (WHERE current_space_id IS NOT NULL OR current_box_id IS NOT NULL))[1],
             (array_agg(assigned_space_id ORDER BY depth) FILTER (WHERE assigned_space_id IS NOT NULL))[1],
             (array_agg(id ORDER BY depth) FILTER (WHERE current_space_id IS NOT NULL OR current_box_id IS NOT NULL))[1],
             (array_agg(id ORDER BY depth) FILTER (WHERE assigned_space_id IS NOT NULL))[1] FROM parents
$$;

CREATE OR REPLACE FUNCTION public.physical_space_claims(p_space bigint)
RETURNS TABLE(aggregation_id bigint,present boolean,home boolean) LANGUAGE sql STABLE AS $$
    WITH RECURSIVE paths(id,side) AS (
        (SELECT id,1 FROM public.aggregations WHERE current_space_id=p_space
         UNION ALL SELECT id,2 FROM public.aggregations WHERE assigned_space_id=p_space)
        -- Keep the child lookup on the parent index for each path.
        UNION ALL SELECT a.id,p.side FROM paths p
        CROSS JOIN LATERAL (
            SELECT id,current_space_id,current_box_id,assigned_space_id
            FROM public.aggregations WHERE parent_aggregation_id=p.id OFFSET 0
        ) a
        WHERE CASE p.side WHEN 1 THEN a.current_space_id IS NULL AND a.current_box_id IS NULL
              AND NOT EXISTS(SELECT FROM public.physical_move_holds h
                             WHERE h.kind='aggregation' AND h.item_id=a.id AND h.transit) ELSE a.assigned_space_id IS NULL END
    ) SELECT a.id,bool_or(p.side=1),bool_or(p.side=2) FROM paths p JOIN public.aggregations a ON a.id=p.id
      WHERE a.medium IN ('mixed','physical') AND (a.current_space_id IS NOT NULL OR a.assigned_space_id IS NOT NULL OR a.current_box_id IS NOT NULL)
        AND a.disposition_status<>10 AND disposition_private.physical_item_remaining('aggregations',a.id)
      GROUP BY a.id
$$;

CREATE OR REPLACE FUNCTION public.physical_space_measures(p_space bigint)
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
            CASE WHEN l.space_type='slot' THEN (NOT (incoming.id IS NOT NULL OR x.here OR x.at_home OR a.at_home>0))::int
                 ELSE l.terminal_limit-a.claimed-coalesce(incoming.demand,0) END AS free,
            CASE WHEN l.space_type='slot' THEN x.here ELSE a.here>=l.terminal_limit END AS is_full
        FROM leaves l LEFT JOIN LATERAL (SELECT * FROM public.physical_incoming WHERE id=l.id OFFSET 0) incoming ON true CROSS JOIN LATERAL (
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

CREATE OR REPLACE FUNCTION public.physical_check_space_load(p_space bigint) RETURNS void LANGUAGE plpgsql AS $$
DECLARE dest record;
BEGIN
    IF p_space IS NULL OR p_space<1 THEN RETURN; END IF;
    -- An inherited location starts at a direct placement or reservation.
    IF NOT EXISTS (SELECT FROM public.aggregations WHERE current_space_id=p_space)
       AND NOT EXISTS (SELECT FROM public.aggregations WHERE assigned_space_id=p_space) THEN
        RETURN;
    END IF;
    SELECT s.id,s.space_type,s.security_level_id,c.terminal_limit,c.box_usage,sl.level_number AS ceiling INTO dest
        FROM public.spaces s JOIN public.space_sites c ON c.id=s.site_id
        JOIN public.security_levels sl ON sl.id=s.security_level_id WHERE s.id=p_space;
    IF NOT FOUND THEN RETURN; END IF;
    IF dest.space_type<>'slot' AND dest.terminal_limit IS NOT NULL AND
       (SELECT count(*) FROM (SELECT aggregation_id FROM public.physical_space_claims(p_space)
           UNION SELECT item_id FROM public.physical_move_holds WHERE destination=p_space AND kind='aggregation') commitments)>dest.terminal_limit THEN
        RAISE EXCEPTION 'The space has insufficient capacity' USING ERRCODE='23514';
    END IF;
    -- Carry the security data with each unit. Only check items in this space.
    IF EXISTS (WITH RECURSIVE units(id,side,medium,security_level_id) AS (
            (SELECT id,1,medium,security_level_id FROM public.aggregations WHERE current_space_id=p_space UNION ALL
             SELECT id,2,medium,security_level_id FROM public.aggregations WHERE assigned_space_id=p_space)
            UNION ALL SELECT a.id,u.side,a.medium,a.security_level_id
              FROM units u JOIN public.aggregations a ON a.parent_aggregation_id=u.id
              WHERE CASE u.side WHEN 1 THEN a.current_space_id IS NULL AND a.current_box_id IS NULL
              AND NOT EXISTS(SELECT FROM public.physical_move_holds h
                             WHERE h.kind='aggregation' AND h.item_id=a.id AND h.transit) ELSE a.assigned_space_id IS NULL END
        ), levels AS (
            SELECT u.security_level_id FROM units u WHERE u.medium<>'digital'
            AND disposition_private.physical_item_remaining('aggregations',u.id)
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

SELECT set_config('app.user_id','',true),set_config('app.actor_type','automated_process',true),
       set_config('app.event_source','migration',true),set_config('app.actor_name','Database migration 171',true);
INSERT INTO public.application_settings(key,value) VALUES ('MOVE_REVIEW_HOURS','48'::jsonb) ON CONFLICT (key) DO NOTHING;
INSERT INTO public.schema_migrations(version) VALUES ('171_physical_move_orders');
COMMIT;
