BEGIN;

CREATE OR REPLACE FUNCTION public.require_physical_request_explanation() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE required boolean;
BEGIN
    IF NEW.reason IS NOT NULL AND NEW.reason ~ '[^[:space:]]' THEN RETURN NEW; END IF;
    required := NEW.action IN ('submit','refer','reject','request_dates','failed_delivery','extend','reject_extension');
    IF NEW.action='cancel' THEN
        SELECT requester_id <> public.current_user_id()
        INTO STRICT required FROM public.physical_requests WHERE id=NEW.request_id;
    ELSIF NEW.action='amend' THEN
        required := OLD.state IN ('approved','preparing');
    ELSIF NEW.action='recall' THEN
        required := OLD.due_at > statement_timestamp();
    END IF;
    IF required THEN
        RAISE EXCEPTION 'An explanation is required for this physical request action' USING ERRCODE='23514';
    END IF;
    NEW.reason := NULL;
    RETURN NEW;
END $$;

INSERT INTO public.schema_migrations(version) VALUES ('163_physical_self_approval');
COMMIT;
