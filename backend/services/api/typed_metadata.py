"""Type metadata participates in the resource owner's write transaction."""

from fastapi import HTTPException
from psycopg.errors import ExclusionViolation
from psycopg.types.json import Jsonb

from .entity_localization import localized_projection, preferred_language_for_user
from .continuity_lock import acquire_continuity_shared_lock
from .resource_types import check_custodian
from .resource_authorization import _audit_governance_bypass


def current_fields(c, kind, resource_id):
    return c.execute(
        """SELECT coalesce(jsonb_object_agg(field_id,resource_field_json(value)),'{}') AS fields
                        FROM resource_type_values WHERE kind=%s AND resource_id=%s""",
        (kind, resource_id),
    ).fetchone()["fields"]


def authorize_creation(c, kind, destination, level_id):
    """Keep creation's existing type/clearance/custodian checks before generation."""
    acquire_continuity_shared_lock(c)
    if destination is None:
        return
    if c.execute("""SELECT id FROM resource_types WHERE kind=%s AND id=%s
        AND user_passes_type_gate(current_user_id(),kind,id,%s,true) FOR SHARE""",
        (kind,destination,level_id)).fetchone() is None:
        raise HTTPException(403,detail={"code":"insufficient_type_access"})
    check_custodian(c,level_id)


def creation_defaults(c, kind, destination, raw):
    """Merge in PostgreSQL so missing/null and exact numeric values stay distinct."""
    return c.execute("""SELECT jsonb_set(%s::jsonb,'{field_values}',
        coalesce((SELECT jsonb_object_agg(id::text,resource_field_json(default_value))
            FROM resource_type_fields WHERE kind=%s AND type_id=%s AND default_value IS DISTINCT FROM NULL),'{}'::jsonb)
        ||coalesce(%s::jsonb->'field_values','{}'::jsonb),true)::text AS raw""",(raw,kind,destination,raw)).fetchone()["raw"]


def validate_creation(c, kind, destination, raw):
    proposed=c.execute("""SELECT coalesce(jsonb_object_agg(field_id,resource_field_json(value)),'{}') AS fields
        FROM resolve_resource_type_values(%s,NULL,%s,coalesce(%s::jsonb->'field_values','{}'::jsonb))""",
        (kind,destination,raw)).fetchone()["fields"]
    return None,{},proposed,None


def prepare_metadata(c, kind, old, destination, level_id, raw, confirmed):
    resource_id = old["id"] if old else None
    source = old["type_id"] if old else None
    acquire_continuity_shared_lock(c)
    checks = [(destination, level_id)]
    if old:
        checks.append((source, old["security_level_id"]))
    for target, required_level in dict.fromkeys(checks):
        if target is None:
            continue
        if (
            c.execute(
                """SELECT id FROM resource_types WHERE kind=%s AND id=%s
                            AND user_passes_type_gate(current_user_id(),kind,id,%s,true) FOR SHARE""",
                (kind, target, required_level),
            ).fetchone()
            is None
        ):
            raise HTTPException(403, detail={"code": "insufficient_type_access"})
    previous = current_fields(c, kind, resource_id) if source is not None else {}
    if source != destination:
        check_custodian(c, level_id)
        if previous and not confirmed:
            raise HTTPException(
                409, detail={"code": "type_change_requires_confirmation"}
            )
    proposed = c.execute(
        """SELECT coalesce(jsonb_object_agg(field_id,resource_field_json(value)),'{}') AS fields
            FROM resolve_resource_type_values(%s,%s,%s,coalesce(%s::jsonb->'field_values','{}'::jsonb))""",
        (kind, resource_id, destination, raw),
    ).fetchone()["fields"]
    if old and (source != destination or previous != proposed):
        c.execute(f"SELECT assert_{kind}_effectively_open(%s)", (resource_id,))
        c.execute("SELECT lock_hold_policy_shared()")
        if c.execute(
            "SELECT resource_state_changes_blocked(%s,%s) AS blocked",
            (kind, resource_id),
        ).fetchone()["blocked"]:
            raise HTTPException(
                409, detail={"code": "effective_hold_prevents_metadata_change"}
            )
        # Lifecycle triggers on the owner-row update still run. Remove old
        # references first so that changing type_id satisfies its composite FK.
        c.execute(
            "DELETE FROM resource_type_values WHERE kind=%s AND resource_id=%s",
            (kind, resource_id),
        )
    return source, previous, proposed, old["security_level_id"] if old else None


def prepare_update(c, kind, existing, payload, raw, metadata_fields):
    fields = payload.model_fields_set
    changes = payload.model_dump(
        exclude_unset=True, exclude={"field_values", "confirm_type_change"}
    )
    destination = payload.type_id if "type_id" in fields else existing["type_id"]
    if not fields.intersection(metadata_fields) or (
        destination is None and existing["type_id"] is None and not payload.field_values
    ):
        return changes, None
    prepared = prepare_metadata(
        c,
        kind,
        existing,
        destination,
        payload.security_level_id or existing["security_level_id"],
        raw,
        payload.confirm_type_change,
    )
    # A field-only update still advances the resource's optimistic version.
    changes["type_id"] = destination
    return changes, prepared


class TypeValueTaken(HTTPException):
    def __init__(self, field_id: int, label: str):
        self.field_id = field_id
        super().__init__(409, detail={
            "code": "type_value_taken",
            "field_id": field_id,
            "message_key": "resource_types.ui.unique_taken",
            "parameters": {"field": label},
        })


def store_values(c, kind, resource_id, destination, proposed):
    # The database enforces equality. Only on a collision do we resolve the
    # permitted field label, without projecting the conflicting resource.
    if not proposed:
        return
    while True:
        try:
            with c.transaction():
                c.execute(
                    """INSERT INTO resource_type_values(kind,resource_id,type_id,field_id,data_type,text_capacity,value)
                    SELECT %s,%s,%s,f.id,f.data_type,f.text_capacity,resource_field_decode(f.data_type,input.value)
                    FROM jsonb_each(%s::jsonb) input JOIN resource_type_fields f ON f.id=input.key::bigint
                    WHERE f.kind=%s AND f.type_id=%s""",
                    (kind, resource_id, destination, Jsonb(proposed), kind, destination),
                )
            return
        except ExclusionViolation as exc:
            if exc.diag.constraint_name != f"{kind}_type_value_taken":
                raise
            field = c.execute("""
                SELECT f.id,f.name,f.translations,current_user_id() AS viewer
                FROM jsonb_each(%s::jsonb) input
                JOIN resource_type_fields f ON f.id=input.key::bigint
                WHERE f.kind=%s AND f.type_id=%s AND f.unique_values AND EXISTS (
                    SELECT FROM resource_type_values v WHERE v.kind=f.kind AND v.unique_values
                      AND resource_unique_value(v.field_id,v.value) IS DISTINCT FROM NULL
                      AND resource_unique_value(v.field_id,v.value)=
                          resource_unique_value(f.id,resource_field_decode(f.data_type,input.value)))
                ORDER BY f.display_order LIMIT 1""", (Jsonb(proposed), kind, destination)).fetchone()
            if field:
                language = preferred_language_for_user(c, field["viewer"])
                raise TypeValueTaken(field["id"], localized_projection(field, language, "name")["name"]) from None
            # The other writer has since released the value. Retry the insert.


def finish_metadata(c, kind, row, prepared):
    source, previous, proposed, previous_level = prepared
    create_privilege = (
        "record.create"
        if kind == "record"
        else (
            "aggregation.create_child"
            if row.get("parent_aggregation_id")
            else "aggregation.create_root"
        )
    )
    destination = row["type_id"]
    if previous != proposed or source != destination:
        store_values(c, kind, row["id"], destination, proposed)
        c.execute(
            "SELECT append_domain_event(%s,%s,'TYPE_METADATA_CHANGED',%s)",
            (
                kind,
                row["id"],
                Jsonb(
                    {
                        "before": {
                            "type_id": source,
                            "security_level_id": previous_level,
                            "field_values": previous,
                        },
                        "after": {
                            "type_id": destination,
                            "security_level_id": row["security_level_id"],
                            "field_values": proposed,
                        },
                    }
                ),
            ),
        )
        if (
            destination is not None
            and not c.execute(
                "SELECT user_has_type_grant(current_user_id(),%s,%s,true) AS allowed",
                (kind, destination),
            ).fetchone()["allowed"]
        ):
            _audit_governance_bypass(
                c,
                kind,
                row["id"],
                f"{kind}.modify" if previous_level is not None else create_privilege,
                "type.use",
                row["security_level_id"],
                type_bypass=True,
            )
    row["field_values"] = proposed
    return row
