BEGIN;

CREATE INDEX physical_active_loans_by_aggregation ON public.physical_request_lines(aggregation_id)
    WHERE state IN ('in_transit', 'on_loan', 'return_in_transit', 'received');

CREATE FUNCTION public.check_digital_medium_storage() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT FROM public.physical_custody WHERE aggregation_id = OLD.id AND received_at IS NULL)
       OR EXISTS (SELECT FROM public.physical_request_lines
                  WHERE (aggregation_id = OLD.id OR unit_id = OLD.id)
                    AND state IN ('in_transit', 'on_loan', 'return_in_transit', 'received')) THEN
        RAISE EXCEPTION USING ERRCODE = '23514', CONSTRAINT = 'aggregation_medium_active_loan',
            MESSAGE = 'Complete the loan return before changing the medium to Digital.';
    END IF;
    IF num_nonnulls(OLD.current_space_id, OLD.assigned_space_id, OLD.current_box_id, OLD.assigned_box_id,
                    NEW.current_space_id, NEW.assigned_space_id, NEW.current_box_id, NEW.assigned_box_id) > 0 THEN
        RAISE EXCEPTION USING ERRCODE = '23514', CONSTRAINT = 'aggregation_medium_storage_assigned',
            MESSAGE = 'Clear the physical location and box assignments before changing the medium to Digital.';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER check_digital_medium_storage BEFORE UPDATE OF medium ON public.aggregations
    FOR EACH ROW WHEN (OLD.medium IN ('physical', 'mixed') AND NEW.medium = 'digital')
    EXECUTE FUNCTION public.check_digital_medium_storage();

-- Lock the requested aggregation and its storage unit until dispatch is complete.
CREATE FUNCTION public.check_custody_medium() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE item record;
BEGIN
    FOR item IN
        SELECT a.medium FROM public.aggregations a
        WHERE a.id = NEW.aggregation_id OR a.id = (
            SELECT l.aggregation_id FROM public.physical_request_lines l WHERE l.id = NEW.line_id)
        ORDER BY a.id FOR NO KEY UPDATE
    LOOP
        IF item.medium = 'digital' THEN
            RAISE EXCEPTION USING ERRCODE = '23514', CONSTRAINT = 'physical_loan_digital_aggregation',
                MESSAGE = 'A digital aggregation cannot go on loan.';
        END IF;
    END LOOP;
    RETURN NEW;
END $$;

CREATE TRIGGER check_custody_medium BEFORE INSERT OR UPDATE OF received_at ON public.physical_custody
    FOR EACH ROW WHEN (NEW.received_at IS NULL) EXECUTE FUNCTION public.check_custody_medium();

INSERT INTO public.schema_migrations(version) VALUES ('147_digital_medium_storage');
COMMIT;
