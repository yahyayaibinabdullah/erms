"""Creation-authorized field hints; never administrator settings or counters."""

from dataclasses import replace
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StrictInt, StrictStr
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from psycopg.types.json import Jsonb

from psycopg import Connection

from . import typed_metadata
from .code_generation import CodeGenerationError, GeneratorConfig, counter_key, is_blank_text, next_serial, render
from .code_generation_store import EFFECTIVE_GENERATORS_SQL, available_type_serial
from .code_generation_creation import generation_context, normalize_create_text
from .entity_localization import preferred_language, localized_projection
from .creation_roles import creation_role_options
from .database import get_connection
from .operation_policy import operation_policy
from .resource_authorization import require_clearance_for_level,require_global,require_resource_operation


router=APIRouter(prefix="/api/v1/code-generation",tags=["code generation"])


@router.get("/bindings")
@operation_policy("relationship_scoped",conditional_global_privileges={
    "query_parameter":"kind","match":"any","when_omitted":[],
    "by_value":{"record":["record.create"],"aggregation":["aggregation.create_root","aggregation.create_child"]}},
    conditional_resource_authorization={"parent":"Existing view and add-record/add-child authority; root requires aggregation.create_root, parent requires aggregation.create_child", "type":"Use selected type"})
def bindings(kind:Literal["record","aggregation"],
             c:Annotated[Connection,Depends(get_connection,scope="function")],
             parent_aggregation_id:int|None=None,type_id:int|None=None,security_level_id:int|None=None,
             field_ids:Annotated[list[int]|None,Query(max_length=100)]=None,
             limit:Annotated[int,Query(ge=1,le=100)]=25,offset:Annotated[int,Query(ge=0)]=0):
    if not authorized_roles(c, kind, parent_aggregation_id, type_id, security_level_id):
        return {"items": [], "total": 0}
    rows=c.execute(f"""WITH matching AS MATERIALIZED (
        SELECT id AS generator_id,name AS generator_name,primary_field,field_id FROM ({EFFECTIVE_GENERATORS_SQL}) AS winner
        WHERE primary_field IS NOT NULL OR field_id=ANY(%s)
        ), total AS(SELECT count(*) AS total FROM matching),page AS(
        SELECT * FROM matching ORDER BY generator_id LIMIT %s OFFSET %s)
        SELECT total.total,to_jsonb(page) AS item FROM total LEFT JOIN page ON true ORDER BY page.generator_id""",
        (kind,type_id,field_ids or [],limit,offset)).fetchall()
    return {"items":[row["item"] for row in rows if row["item"] is not None and row["item"]["generator_id"] is not None],
            "total":rows[0]["total"]}



def authorized_roles(c, kind, parent_aggregation_id, type_id, security_level_id):
    privilege="record.create" if kind=="record" else "aggregation.create_child" if parent_aggregation_id is not None else "aggregation.create_root"
    require_global(c,privilege)
    if kind=="record" and parent_aggregation_id is None:
        return []
    parent=None
    if parent_aggregation_id is not None:
        parent=require_resource_operation(c,"aggregation",parent_aggregation_id,privilege,
            "aggregation.add_record" if kind=="record" else "aggregation.add_child",lock=False)
    roles = creation_role_options(c,parent_aggregation_id)
    if not roles:
        raise CodeGenerationError("code_generator_access_denied")
    level=security_level_id or (parent["security_level_id"] if kind=="aggregation" and parent else
        c.execute("SELECT lowest_security_level_id() AS id").fetchone()["id"])
    require_clearance_for_level(c,level)
    typed_metadata.authorize_creation(c,kind,type_id,level)
    return roles


class PreviewItem(BaseModel):
    generation_intent: dict = Field(default_factory=dict)
    primary_values: dict[str, StrictStr | StrictInt | None] = Field(default_factory=dict)
    field_values: dict[str, StrictStr | None] = Field(default_factory=dict)


class FieldPreviewRequest(BaseModel):
    generator_ids: list[int] = Field(min_length=1, max_length=100)
    items: list[PreviewItem] = Field(min_length=1)
    parent_aggregation_id: int | None = None
    classification_id: int | None = None
    type_id: int | None = None
    creator_acl_role_id: int | None = None
    security_level_id: int | None = None


@router.post("/field-previews")
@operation_policy("relationship_scoped", conditional_resource_authorization={
    "creation": "Requires the same creation privilege, parent operation, clearance and type use as binding discovery. A selected role must be eligible for the parent."})
def field_previews(kind: Literal["record", "aggregation"], body: FieldPreviewRequest, request: Request,
                   c: Annotated[Connection, Depends(get_connection, scope="function")]):
    roles = authorized_roles(c, kind, body.parent_aggregation_id, body.type_id, body.security_level_id)
    results = [{} for _ in body.items]
    if not roles:
        return {"items": results}
    role = next((r for r in roles if r["role_id"] == body.creator_acl_role_id), None)
    if body.creator_acl_role_id is not None and role is None:
        raise HTTPException(403, detail={"code": "creator_acl_role_not_eligible"})
    if len(roles) == 1:
        role = roles[0]
    definitions = c.execute(f"""SELECT g.*, target.unique_values, resource_field_json(target.default_value) AS target_default,
            coalesce(src.fields,'{{}}'::jsonb) AS sources
        FROM ({EFFECTIVE_GENERATORS_SQL}) g LEFT JOIN resource_type_fields target ON target.id=g.field_id
        LEFT JOIN LATERAL (
            SELECT jsonb_object_agg('TYPE.'||f.code, jsonb_build_object('id',f.id,'name',f.name,
                'translations',f.translations,'default',resource_field_json(f.default_value))) AS fields
            FROM code_generator_field_sources s JOIN resource_type_fields f ON f.id=s.field_id
            WHERE s.generator_id=g.id) src ON true
        WHERE g.id=ANY(%s) AND g.primary_field IS DISTINCT FROM %s""",
        (kind, body.type_id, body.generator_ids, kind + "_number")).fetchall()
    if not definitions:
        return {"items": results}
    context = generation_context(c, parent_id=body.parent_aggregation_id, classification_id=body.classification_id,
                                 owner_org_unit_id=role["org_unit_id"] if role else None,
                                 role_id=role["role_id"] if role else None)
    language = preferred_language(c, request)
    configs = [(row, GeneratorConfig.from_mapping(row)) for row in definitions]
    keys = []
    for row, config in configs:
        if config.has_serial:
            try:
                key = counter_key(config, context)
            except CodeGenerationError:
                continue  # A missing scope is reported beside the corresponding field below.
            keys.append(dict(id=row["id"], scope=key.scope_kind, sid=key.scope_id,
                             reset=key.reset_frequency, period=key.period_bucket.isoformat()))
    states = {r["generator_id"]: r for r in c.execute("""SELECT c.generator_id,c.last_serial,c.forward_next
        FROM jsonb_to_recordset(%s) AS k(id bigint, scope text, sid bigint, reset text, period date)
        JOIN code_generator_counters c ON (c.generator_id,c.scope_kind,c.scope_id,c.reset_frequency,c.period_bucket)
        =(k.id,k.scope,k.sid,k.reset,k.period)""", (Jsonb(keys),))} if keys else {}
    primaries = [normalize_create_text(kind, dict(item.primary_values), item.generation_intent) for item in body.items]
    for row, config in configs:
        state = states.get(row["id"], {})
        last, forward = state.get("last_serial"), state.get("forward_next")
        reserved = [v for item in body.items if (v := item.field_values.get(str(row["field_id"]))) is not None] if row["unique_values"] else []
        for item, primary, output in zip(body.items, primaries, results, strict=True):
            target = row["primary_field"] or str(row["field_id"])
            supplied = (primary.get(target) if row["primary_field"] else
                        item.field_values.get(target, row["target_default"]))
            if not is_blank_text(supplied):
                continue
            sources = {}
            for token in config.source_tokens:
                if token in ("PRIMARY.CURRENT_LOCATION","PRIMARY.ASSIGNED_LOCATION"):
                    from .code_generation_creation import placement_source
                    sources[token]=placement_source(c,primary,token.split(".")[1])
                elif token.startswith("PRIMARY."):
                    sources[token] = primary.get(token.split(".")[1].lower())
                else:
                    field = row["sources"][token]
                    sources[token] = item.field_values.get(str(field["id"]), field["default"])
            try:
                item_context = replace(context, source_values=sources)
                serial = None
                if config.has_serial:
                    counter_key(config, context)
                    serial = next_serial(config, last, forward)
                    if row["unique_values"]:
                        serial = available_type_serial(c, kind, row["field_id"], config, item_context, serial, reserved)
                value = render(config, item_context, serial)
                if row["unique_values"]:
                    reserved.append(value)
                output[target] = {"value": value}
                last, forward = serial, None
            except CodeGenerationError as error:
                if error.code == "code_generator_missing_context":
                    source = row["sources"].get(error.field)
                    output[target] = ({"missing_label": localized_projection(source, language, "name")["name"]}
                                      if source else {"missing": error.field})
                elif error.code == "code_generator_length_exceeded":
                    output[target] = {"maximum": config.max_code_length}
                else:
                    raise
    return {"items": results}
