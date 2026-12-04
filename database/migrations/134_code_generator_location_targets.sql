BEGIN;

LOCK TABLE public.code_generators IN ACCESS EXCLUSIVE MODE;
DO $$
DECLARE
    conflicting_generators text;
BEGIN
    SELECT string_agg(format('%s (#%s)', name, id), ', ' ORDER BY id)
      INTO conflicting_generators
      FROM public.code_generators
     WHERE primary_field IN ('assigned_location', 'current_location');
    IF conflicting_generators IS NOT NULL THEN
        RAISE EXCEPTION 'Code generators still target physical location fields.'
            USING ERRCODE = '23514', DETAIL = conflicting_generators,
                  HINT = 'In System settings > Code generation, select a different target or explicitly retire each listed generator, then retry the upgrade. Disabling a generator keeps its target.';
    END IF;
END;
$$;

ALTER TABLE public.code_generators
    DROP CONSTRAINT code_generators_primary_text,
    ADD CONSTRAINT code_generators_primary_text CHECK (primary_field IS NULL OR
        (kind='record' AND primary_field IN ('record_number','title','description')) OR
        (kind='aggregation' AND primary_field IN ('aggregation_number','title','description')));

INSERT INTO public.schema_migrations(version) VALUES ('134_code_generator_location_targets');
COMMIT;
