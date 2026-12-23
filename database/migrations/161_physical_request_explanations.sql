BEGIN;

ALTER TABLE public.physical_request_lines ALTER COLUMN reason DROP NOT NULL;

CREATE FUNCTION public.require_physical_request_explanation() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE required boolean;
BEGIN
    IF NEW.reason IS NOT NULL AND NEW.reason ~ '[^[:space:]]' THEN RETURN NEW; END IF;
    required := NEW.action IN ('submit','refer','reject','request_dates','failed_delivery','extend','reject_extension');
    IF NEW.action IN ('approve','approve_extension','cancel') THEN
        SELECT CASE WHEN NEW.action='cancel' THEN requester_id <> public.current_user_id()
                    ELSE requester_id = public.current_user_id() END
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
CREATE TRIGGER require_physical_request_explanation BEFORE INSERT OR UPDATE ON public.physical_request_lines
    FOR EACH ROW EXECUTE FUNCTION public.require_physical_request_explanation();

INSERT INTO public.schema_migrations(version) VALUES ('161_physical_request_explanations');
COMMIT;
