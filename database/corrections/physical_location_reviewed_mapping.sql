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
