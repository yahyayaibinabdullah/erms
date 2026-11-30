BEGIN;

CREATE OR REPLACE FUNCTION public.code_generator_parts(pattern text)
RETURNS TABLE(literal text, placeholder text)
LANGUAGE plpgsql IMMUTABLE STRICT AS $$
DECLARE pos integer := 1; ending integer; pair text; buffer text := ''; token text; serials integer := 0;
BEGIN
    WHILE pos <= char_length(pattern) LOOP
        pair := substr(pattern,pos,2);
        IF pair IN ('{{','}}') THEN
            buffer := buffer || substr(pair,1,1); pos := pos+2;
        ELSIF substr(pattern,pos,1)='{' THEN
            IF buffer<>'' THEN literal:=buffer; placeholder:=NULL; RETURN NEXT; buffer:=''; END IF;
            ending:=strpos(substr(pattern,pos+1),'}');
            IF ending=0 THEN RAISE EXCEPTION 'code_generator_invalid_pattern' USING ERRCODE='23514'; END IF;
            token:=substr(pattern,pos+1,ending-1);
            IF token NOT IN ('YYYY','YY','MM','DD','DATE','PARENT_AGGREGATION_NUMBER',
                             'CLASSIFICATION_CODE','CLASSIFICATION_SCHEME_CODE','ORG_UNIT_CODE','ROLE_CODE','SERIAL') AND NOT (
                split_part(token,'.',1) IN ('PRIMARY','TYPE') AND
                token = split_part(token,'.',1) || '.' || public.resource_field_code(split_part(token,'.',2)) AND
                split_part(token,'.',2) <> '') THEN
                RAISE EXCEPTION 'code_generator_invalid_pattern' USING ERRCODE='23514';
            END IF;
            IF token='SERIAL' THEN serials:=serials+1; END IF;
            literal:=''; placeholder:=token; RETURN NEXT; pos:=pos+ending+1;
        ELSIF substr(pattern,pos,1)='}' THEN
            RAISE EXCEPTION 'code_generator_invalid_pattern' USING ERRCODE='23514';
        ELSE buffer:=buffer || substr(pattern,pos,1); pos:=pos+1;
        END IF;
    END LOOP;
    IF buffer<>'' THEN literal:=buffer; placeholder:=NULL; RETURN NEXT; END IF;
    IF serials>1 OR NOT public.resource_type_has_text(pattern) THEN RAISE EXCEPTION 'code_generator_invalid_pattern' USING ERRCODE='23514'; END IF;
END $$;

CREATE OR REPLACE FUNCTION public.guard_code_generator() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE old_field bigint; old_kind text; old_primary text; guard_key bigint; tokens text[]; minimum_length integer;
        field public.resource_type_fields%ROWTYPE; installer boolean; source_codes text[];
BEGIN
    installer:=current_user_id() IS NULL AND coalesce(current_setting('app.event_source',true),'') IN ('seeding','migration');
    IF NOT installer AND (NOT coalesce(user_has_global_privilege(current_user_id(),'app.settings.manage'),false) OR
        NOT EXISTS(SELECT FROM users WHERE id=current_user_id() AND account_type='person' AND status='active')) THEN
        RAISE EXCEPTION 'code_generator_access_denied' USING ERRCODE='42501';
    END IF;
    IF TG_OP<>'INSERT' AND NOT installer AND NOT resource_type_has_text(coalesce(current_setting('app.change_reason',true),'')) THEN
        RAISE EXCEPTION 'code_generator_reason_required' USING ERRCODE='23514';
    END IF;
    IF TG_OP<>'INSERT' THEN old_field:=OLD.field_id; old_kind:=OLD.kind; old_primary:=OLD.primary_field; END IF;
    -- Lock targets and source fields in the same order as creation, before binding guards.
    IF TG_OP<>'DELETE' AND NEW.retired_target IS NULL AND strpos(NEW.pattern,'{TYPE.')>0 THEN
        SELECT array_agg(split_part(placeholder,'.',2)) INTO source_codes
          FROM code_generator_parts(NEW.pattern) WHERE split_part(placeholder,'.',1)='TYPE';
    END IF;
    PERFORM id FROM resource_type_fields WHERE id=ANY(array_remove(ARRAY[old_field,
        CASE WHEN TG_OP<>'DELETE' THEN NEW.field_id END],NULL))
        OR (kind=NEW.kind AND type_id=NEW.type_id AND code=ANY(source_codes))
        ORDER BY id FOR SHARE;
    FOR guard_key IN SELECT DISTINCT key FROM unnest(ARRAY[
        code_generator_binding_key(old_kind,old_primary,old_field),
        CASE WHEN TG_OP<>'DELETE' THEN code_generator_binding_key(NEW.kind,NEW.primary_field,NEW.field_id) END
    ]) key WHERE key IS NOT NULL ORDER BY key LOOP
        PERFORM pg_advisory_xact_lock(guard_key);
    END LOOP;
    IF TG_OP<>'INSERT' AND OLD.retired_target IS NOT NULL THEN
        RAISE EXCEPTION 'code_generator_retired' USING ERRCODE='23514';
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    IF NEW.retired_target IS NOT NULL THEN
        IF TG_OP<>'UPDATE' THEN
            RAISE EXCEPTION 'code_generator_invalid_target' USING ERRCODE='23514';
        END IF;
        -- Wait for any final counter write after acquiring the target locks.
        PERFORM id FROM code_generators WHERE id=OLD.id FOR UPDATE;
        -- Use the stored definition, never caller-supplied historical settings.
        NEW:=OLD;
        NEW.retired_target:=code_generator_snapshot(OLD)->'target_snapshot';
        IF OLD.primary_field IS NULL AND OLD.field_id IS NULL THEN
            -- An older installation may already have detached this definition.
            SELECT coalesce((
                SELECT before_state->'target_snapshot' FROM event_history
                WHERE entity_type='code_generator' AND entity_id=OLD.id
                  AND (before_state->>'primary_field' IS NOT NULL OR before_state->>'field_id' IS NOT NULL)
                ORDER BY id DESC LIMIT 1
            ),NEW.retired_target) INTO NEW.retired_target;
        END IF;
        NEW.enabled:=false;
        NEW.primary_field:=NULL;
        NEW.type_id:=NULL;
        NEW.field_id:=NULL;
        NEW.applies_to:='all';
    ELSIF TG_OP='UPDATE' AND (OLD.primary_field IS NOT NULL OR OLD.field_id IS NOT NULL)
           AND NEW.primary_field IS NULL AND NEW.field_id IS NULL THEN
        RAISE EXCEPTION 'code_generator_invalid_target' USING ERRCODE='23514';
    END IF;
    IF TG_OP='UPDATE' AND NEW.id IS DISTINCT FROM OLD.id THEN
        RAISE EXCEPTION 'code_generator_identity_immutable' USING ERRCODE='23514';
    END IF;
    IF NEW.field_id IS NOT NULL THEN
        SELECT * INTO field FROM resource_type_fields WHERE id=NEW.field_id;
        IF NOT FOUND OR (field.kind,field.type_id,field.data_type) IS DISTINCT FROM (NEW.kind,NEW.type_id,'text'::text) THEN
            RAISE EXCEPTION 'code_generator_invalid_target' USING ERRCODE='23514';
        END IF;
        IF NEW.max_code_length>field.max_length THEN
            RAISE EXCEPTION 'code_generator_length_exceeded' USING ERRCODE='23514';
        END IF;
    ELSIF NEW.primary_field IN ('assigned_location','current_location') AND NEW.max_code_length>200 THEN
        RAISE EXCEPTION 'code_generator_length_exceeded' USING ERRCODE='23514';
    END IF;
    SELECT array_agg(placeholder) FILTER(WHERE placeholder IS NOT NULL),
           sum(CASE WHEN placeholder IS NULL THEN char_length(literal)
                    WHEN placeholder='SERIAL' THEN greatest(NEW.padding_width,char_length(trunc(NEW.start)::text))
                    WHEN placeholder='YYYY' THEN 4 WHEN placeholder IN ('YY','MM','DD') THEN 2
                    WHEN placeholder='DATE' THEN 8 ELSE 1 END)
      INTO tokens,minimum_length FROM code_generator_parts(NEW.pattern);
    IF NOT coalesce('SERIAL'=ANY(tokens),false) THEN
        NEW.scope:='generator'; NEW.reset_frequency:='never'; NEW.start:=1; NEW.increment:=1; NEW.padding_width:=0;
    END IF;
    IF minimum_length>NEW.max_code_length THEN RAISE EXCEPTION 'code_generator_length_exceeded' USING ERRCODE='23514'; END IF;
    IF NEW.reset_frequency IN ('yearly','monthly') AND NOT tokens && ARRAY['YYYY','YY','DATE'] THEN
        RAISE EXCEPTION 'code_generator_invalid_reset' USING ERRCODE='23514';
    END IF;
    IF NEW.reset_frequency='monthly' AND NOT tokens && ARRAY['MM','DATE'] THEN
        RAISE EXCEPTION 'code_generator_invalid_reset' USING ERRCODE='23514';
    END IF;
    IF NEW.scope='org_unit' AND NOT 'ORG_UNIT_CODE'=ANY(tokens) THEN
        RAISE EXCEPTION 'code_generator_invalid_scope' USING ERRCODE='23514';
    END IF;
    IF NEW.primary_field IN ('record_number','aggregation_number') AND
       ((NEW.scope='parent_aggregation' AND NOT 'PARENT_AGGREGATION_NUMBER'=ANY(tokens)) OR
        (NEW.scope='classification' AND NOT tokens @> ARRAY['CLASSIFICATION_SCHEME_CODE','CLASSIFICATION_CODE'])) THEN
        RAISE EXCEPTION 'code_generator_invalid_scope' USING ERRCODE='23514';
    END IF;
    NEW.version:=CASE WHEN TG_OP='INSERT' THEN 1 ELSE OLD.version+1 END;
    NEW.date_updated:=CURRENT_TIMESTAMP; NEW.updated_by_user_id:=current_user_id();
    RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION public.guard_code_generator_counter() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE definition public.code_generators; expected numeric; installer boolean; consumed_override boolean;
BEGIN
    SELECT * INTO STRICT definition FROM code_generators WHERE id=NEW.generator_id FOR KEY SHARE;
    IF definition.retired_target IS NOT NULL THEN
        RAISE EXCEPTION 'code_generator_retired' USING ERRCODE='23514';
    END IF;
    IF strpos(definition.pattern,'{SERIAL}')=0 OR (strpos(definition.pattern,'{{')>0 AND
        NOT EXISTS(SELECT FROM code_generator_parts(definition.pattern) WHERE placeholder='SERIAL')) THEN
        RAISE EXCEPTION 'code_generator_no_counter' USING ERRCODE='23514';
    END IF;
    installer:=current_user_id() IS NULL AND coalesce(current_setting('app.event_source',true),'') IN ('seeding','migration');
    IF TG_OP='UPDATE' THEN
        IF (NEW.generator_id,NEW.scope_kind,NEW.scope_id,NEW.reset_frequency,NEW.period_bucket) IS DISTINCT FROM
           (OLD.generator_id,OLD.scope_kind,OLD.scope_id,OLD.reset_frequency,OLD.period_bucket) THEN
            RAISE EXCEPTION 'code_generator_counter_identity_immutable' USING ERRCODE='23514';
        END IF;
        expected:=coalesce(OLD.forward_next,OLD.last_serial+definition.increment,definition.start);
        IF OLD.last_serial IS NOT NULL AND (NEW.last_serial IS NULL OR NEW.last_serial<OLD.last_serial) THEN
            RAISE EXCEPTION 'code_generator_counter_cannot_rewind' USING ERRCODE='23514';
        END IF;
        IF NEW.last_serial IS DISTINCT FROM OLD.last_serial AND
           (NEW.last_serial<expected OR mod(NEW.last_serial-expected,definition.increment)<>0) THEN
            RAISE EXCEPTION 'code_generator_invalid_counter_advance' USING ERRCODE='23514';
        END IF;
        consumed_override:=OLD.forward_next IS NOT NULL AND NEW.forward_next IS NULL
            AND NEW.last_serial IS DISTINCT FROM OLD.last_serial AND NEW.last_serial>=OLD.forward_next;
        IF NEW.forward_next IS DISTINCT FROM OLD.forward_next AND NOT coalesce(consumed_override,false) THEN
            IF NEW.forward_next IS NULL OR NEW.forward_next<=expected OR NEW.last_serial IS DISTINCT FROM OLD.last_serial THEN
                RAISE EXCEPTION 'code_generator_backward_adjustment' USING ERRCODE='23514';
            END IF;
            IF NOT installer AND NOT coalesce(user_has_global_privilege(current_user_id(),'app.settings.manage'),false) THEN
                RAISE EXCEPTION 'code_generator_access_denied' USING ERRCODE='42501';
            END IF;
            IF NOT installer AND NOT resource_type_has_text(coalesce(current_setting('app.change_reason',true),'')) THEN
                RAISE EXCEPTION 'code_generator_reason_required' USING ERRCODE='23514';
            END IF;
        END IF;
        NEW.version:=OLD.version+1;
    ELSE
        NEW.version:=1;
        IF NEW.last_serial IS NOT NULL AND
           (NEW.last_serial<definition.start OR mod(NEW.last_serial-definition.start,definition.increment)<>0) THEN
            RAISE EXCEPTION 'code_generator_invalid_counter_advance' USING ERRCODE='23514';
        END IF;
        IF NEW.forward_next IS NOT NULL THEN
            IF NEW.last_serial IS NOT NULL OR NEW.forward_next<=definition.start THEN
                RAISE EXCEPTION 'code_generator_backward_adjustment' USING ERRCODE='23514';
            END IF;
            IF NOT installer AND NOT coalesce(user_has_global_privilege(current_user_id(),'app.settings.manage'),false) THEN
                RAISE EXCEPTION 'code_generator_access_denied' USING ERRCODE='42501';
            END IF;
            IF NOT installer AND NOT resource_type_has_text(coalesce(current_setting('app.change_reason',true),'')) THEN
                RAISE EXCEPTION 'code_generator_reason_required' USING ERRCODE='23514';
            END IF;
        END IF;
    END IF;
    RETURN NEW;
END $$;

INSERT INTO public.schema_migrations(version) VALUES ('131_optional_generator_serial');

COMMIT;
