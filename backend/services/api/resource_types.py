"""Administration and scoped definition selectors for the two metadata catalogues."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from psycopg import Connection
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from .authorization_admin import qualified_custodian_count
from .authorization_policy import require_global_privilege
from .concurrency import expected_version
from .continuity_lock import acquire_continuity_lock
from .database import get_connection
from .dashboard_visibility import AUTHORITY_CTES
from .entity_localization import localized_labels, localized_projection, preferred_language
from .metadata_json import JsonSource
from .operation_policy import operation_policy
from .schemas import NonBlankString
from .resource_authorization import require_global


class Definition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: NonBlankString
    translations: dict[str, dict[str, str]] | None = None


class TypeDefinition(Definition):
    description: str | None = None


class ChoiceDefinition(Definition):
    display_order: int


class FieldDefinition(Definition):
    code: NonBlankString | None = None
    display_order: int | None = None
    data_type: Literal[
        "text", "integer", "decimal", "boolean", "date", "datetime", "single_choice"
    ]
    max_length: int | None = Field(default=None, gt=0, le=2_147_483_647)
    unique_values: bool = False
    required: bool = False
    # Decimal strings keep full precision through JSON transports.
    default: str | int | bool | float | None = None


class FieldPosition(BaseModel):
    position: int = Field(ge=1)


class RoleGrant(BaseModel):
    can_see: bool
    can_use: bool


class NewRoleGrant(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    role_id: Annotated[int, Field(gt=0, le=2**63 - 1)] | Literal["everyone"]
    # Every entry grants See. Use adds mutation access for this principal.
    can_use: bool


class TypeGrants(BaseModel):
    model_config = ConfigDict(extra="forbid")
    see_role_ids: set[int]
    use_role_ids: set[int]


Database = Annotated[Connection, Depends(get_connection, scope="function")]
Version = Annotated[int, Depends(expected_version)]
PageSize = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


def check_custodian(c, level_id):
    if level_id is not None and not qualified_custodian_count(c, level_id):
        raise HTTPException(
            409, detail={"code": "resource_without_effective_custodian"}
        )


def administration_privilege(kind):
    return f"{kind}_types.administer"


def lock_administration(c, kind):
    acquire_continuity_lock(c)
    require_global(c, administration_privilege(kind))


def type_locked(c, kind, type_id, version):
    lock_administration(c, kind)
    row = c.execute(
        "SELECT * FROM resource_types WHERE kind=%s AND id=%s FOR UPDATE",
        (kind, type_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, detail="Type not found")
    if row["version"] != version:
        raise HTTPException(412, detail="Type definition has changed")


def touch(c, kind, type_id):
    # One version protects the type, its fields, choices and grants as a unit.
    return c.execute(
        "UPDATE resource_types SET name=name WHERE kind=%s AND id=%s RETURNING version",
        (kind, type_id),
    ).fetchone()["version"]


def field_position(c, kind, type_id, requested, previous=None):
    """The caller holds the type lock. Open a slot before writing the target field."""
    if requested is None and previous is not None:
        return previous
    last = c.execute(
        "SELECT coalesce(max(display_order),0) AS last FROM resource_type_fields WHERE kind=%s AND type_id=%s",
        (kind, type_id),
    ).fetchone()["last"]
    end = last + 1 if previous is None else last
    target = end if requested is None else min(end, max(1, requested))
    origin = end if previous is None else previous
    if target != origin:
        c.execute("SET CONSTRAINTS resource_field_position_unique DEFERRED")
        if target < origin:
            start, stop, delta = target, origin - 1, 1
        else:
            start, stop, delta = origin + 1, target, -1
        c.execute(
            """UPDATE resource_type_fields SET display_order=display_order+%s
               WHERE kind=%s AND type_id=%s AND display_order BETWEEN %s AND %s""",
            (delta, kind, type_id, start, stop),
        )
    return target


def translated(row, language):
    return {**row, "localized": localized_projection(row, language, "name")}


def field_row(c, kind, type_id, field_id):
    row = c.execute(
        """SELECT id,name,code,translations,display_order,required,unique_values,max_length,data_type,
                              resource_field_json(default_value) AS "default"
                       FROM resource_type_fields WHERE kind=%s AND type_id=%s AND id=%s""",
        (kind, type_id, field_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, detail="Field not found")
    return row


def catalogue(kind):
    table = "records" if kind == "record" else "aggregations"
    prefix = f"/api/v1/{kind}-types"
    admin = APIRouter(
        prefix=prefix,
        dependencies=[Depends(require_global_privilege(administration_privilege(kind)))],
    )
    options = APIRouter(prefix=prefix)

    selector_policy = operation_policy(
        "resource_scoped",
        conditional_resource_authorization={
            "type": "effective See or Use grant or governance"
        },
    )

    def definition_page(
        c, request, source, args, order, limit, offset, q, selected, paged, descending, *,
        search_columns=("name",), pin_everyone=False
    ):
        # Callers supply fixed SQL and sort columns. Count and page share one snapshot.
        language = preferred_language(c, request)
        ordering = (
            ("localized_name" if order == "name" else order)
            + (" DESC" if descending else " ASC")
            + ", id"
        )
        if pin_everyone:
            ordering = "(principal_type='everyone') DESC, " + ordering
        # The columns are fixed by each endpoint. Only the search term comes from the client.
        text_match = " OR ".join(f"position(lower(%s) IN lower(e.{column}))>0" for column in search_columns)
        rows = c.execute(
            f"""WITH eligible AS ({source}), matches AS MATERIALIZED (
            SELECT e.*, coalesce(nullif(translations->%s->>'name',''),nullif(translations->%s->>'name',''),name)
                        AS localized_name
            FROM eligible e WHERE (%s::bigint IS NULL OR id=%s)
            AND ({text_match} OR EXISTS (
                SELECT FROM jsonb_each(translations) l WHERE position(lower(%s) IN lower(l.value->>'name'))>0))
            ), page AS (SELECT * FROM matches ORDER BY {ordering} LIMIT %s OFFSET %s)
            SELECT page.*, count_rows.total FROM (SELECT count(*) AS total FROM matches) count_rows
            LEFT JOIN page ON true ORDER BY {ordering}""",
            (
                *args,
                language,
                language.split("-")[0],
                selected,
                selected,
                *(q for _ in search_columns),
                q,
                limit,
                offset,
            ),
        ).fetchall()
        total = rows[0]["total"]
        items = []
        for row in rows:
            row.pop("total")
            row.pop("localized_name")
            if row.get("principal_type") == "everyone":
                row["id"] = "everyone"
            if row["id"] is not None:
                items.append(translated(row, language))
        return {"items": items, "total": total} if paged else items

    # Resolve role membership once for the catalogue page.
    eligible_types = f"""WITH RECURSIVE {AUTHORITY_CTES}
        SELECT t.* FROM resource_types t WHERE kind=%s AND
        (EXISTS (SELECT FROM effective_roles WHERE is_information_governance) OR
         t.id IN (SELECT g.type_id FROM accessible_types g
                  WHERE g.kind=t.kind AND (NOT %s OR g.can_use)))"""

    @options.get("/options")
    @selector_policy
    def select_types(
        request: Request,
        c: Database,
        access: Literal["see", "use"] = "see",
        q: str = "",
        selected: int | None = None,
        limit: PageSize = 25,
        offset: Offset = 0,
        paged: bool = False,
        descending: bool = False,
    ):
        return definition_page(
            c,
            request,
            eligible_types,
            (kind, access == "use"),
            "name",
            limit,
            offset,
            q,
            selected,
            paged,
            descending,
        )

    def visible_type(c, type_id, access):
        row = c.execute(
            "SELECT * FROM (" + eligible_types + ") visible WHERE id=%s",
            (kind, access == "use", type_id),
        ).fetchone()
        if row is None:
            raise HTTPException(404, detail="Type not found")
        return row

    @options.get("/options/{type_id}")
    @selector_policy
    def selected_type(
        type_id: int,
        request: Request,
        c: Database,
        access: Literal["see", "use"] = "see",
    ):
        return translated(
            visible_type(c, type_id, access), preferred_language(c, request)
        )

    field_source = """SELECT id,name,code,translations,display_order,required,unique_values,max_length,data_type,
                       resource_field_json(default_value) AS "default" FROM resource_type_fields WHERE kind=%s AND type_id=%s"""
    choice_source = """SELECT id,name,translations,display_order FROM resource_field_choices WHERE field_id=%s"""

    @options.get("/options/{type_id}/fields")
    @selector_policy
    def options_fields(
        type_id: int,
        request: Request,
        c: Database,
        access: Literal["see", "use"] = "see",
        q: str = "",
        selected: int | None = None,
        limit: PageSize = 25,
        offset: Offset = 0,
        paged: bool = False,
        descending: bool = False,
        sort: Literal["name", "display_order"] = "display_order",
    ):
        visible_type(c, type_id, access)
        return definition_page(
            c,
            request,
            field_source,
            (kind, type_id),
            sort,
            limit,
            offset,
            q,
            selected,
            paged,
            descending,
        )

    @options.get("/options/{type_id}/fields/{field_id}/choices")
    @selector_policy
    def options_choices(
        type_id: int,
        field_id: int,
        request: Request,
        c: Database,
        access: Literal["see", "use"] = "see",
        q: str = "",
        selected: int | None = None,
        limit: PageSize = 25,
        offset: Offset = 0,
        paged: bool = False,
        descending: bool = False,
        sort: Literal["name", "display_order"] = "display_order",
    ):
        visible_type(c, type_id, access)
        field_row(c, kind, type_id, field_id)
        return definition_page(
            c,
            request,
            choice_source,
            (field_id,),
            sort,
            limit,
            offset,
            q,
            selected,
            paged,
            descending,
        )

    @admin.get("")
    def admin_types(
        request: Request,
        c: Database,
        q: str = "",
        selected: int | None = None,
        limit: PageSize = 25,
        offset: Offset = 0,
        paged: bool = False,
        descending: bool = False,
        sort: Literal["name", "display_order"] = "display_order",
    ):
        return definition_page(
            c,
            request,
            "SELECT * FROM resource_types WHERE kind=%s",
            (kind,),
            "name",
            limit,
            offset,
            q,
            selected,
            paged,
            descending,
        )

    @admin.get("/{type_id}/fields")
    def admin_fields(
        type_id: int,
        request: Request,
        c: Database,
        q: str = "",
        selected: int | None = None,
        limit: PageSize = 25,
        offset: Offset = 0,
        paged: bool = False,
        descending: bool = False,
        sort: Literal["name", "code", "display_order"] = "display_order",
    ):
        read_type(type_id, c)
        return definition_page(
            c,
            request,
            field_source,
            (kind, type_id),
            sort,
            limit,
            offset,
            q,
            selected,
            paged,
            descending,
        )

    @admin.get("/{type_id}/fields/{field_id}/choices")
    def admin_choices(
        type_id: int,
        field_id: int,
        request: Request,
        c: Database,
        q: str = "",
        selected: int | None = None,
        limit: PageSize = 25,
        offset: Offset = 0,
        paged: bool = False,
        descending: bool = False,
        sort: Literal["name", "display_order"] = "display_order",
    ):
        read_type(type_id, c)
        field_row(c, kind, type_id, field_id)
        return definition_page(
            c,
            request,
            choice_source,
            (field_id,),
            sort,
            limit,
            offset,
            q,
            selected,
            paged,
            descending,
        )

    @admin.post("", status_code=201)
    def create_type(body: TypeDefinition, c: Database):
        lock_administration(c, kind)
        return c.execute(
            """INSERT INTO resource_types(kind,name,description,translations) VALUES (%s,%s,%s,%s) RETURNING *""",
            (
                kind,
                body.name,
                body.description,
                Jsonb(body.translations) if body.translations else None,
            ),
        ).fetchone()

    @admin.get("/{type_id}")
    def read_type(type_id: int, c: Database):
        row = c.execute(
            "SELECT * FROM resource_types WHERE kind=%s AND id=%s", (kind, type_id)
        ).fetchone()
        if row is None:
            raise HTTPException(404, detail="Type not found")
        return row

    @admin.put("/{type_id}")
    def update_type(type_id: int, body: TypeDefinition, version: Version, c: Database):
        type_locked(c, kind, type_id, version)
        return c.execute(
            """UPDATE resource_types SET name=%s,description=%s,translations=%s
                            WHERE kind=%s AND id=%s RETURNING *""",
            (
                body.name,
                body.description,
                Jsonb(body.translations) if body.translations else None,
                kind,
                type_id,
            ),
        ).fetchone()

    @admin.delete("/{type_id}", status_code=204)
    def delete_type(type_id: int, version: Version, c: Database):
        type_locked(c, kind, type_id, version)
        c.execute("DELETE FROM resource_types WHERE kind=%s AND id=%s", (kind, type_id))

    @admin.post("/{type_id}/fields", status_code=201)
    def create_field(
        type_id: int,
        body: FieldDefinition,
        raw: JsonSource,
        version: Version,
        c: Database,
    ):
        type_locked(c, kind, type_id, version)
        field_id = c.execute(
            """INSERT INTO resource_type_fields(kind,type_id,name,code,translations,display_order,required,unique_values,
            max_length,data_type,default_value) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,resource_field_decode(%s,(%s::jsonb)->'default')) RETURNING id""",
            (
                kind,
                type_id,
                body.name,
                body.code,
                Jsonb(body.translations) if body.translations else None,
                field_position(c, kind, type_id, body.display_order),
                body.required,
                body.unique_values,
                body.max_length,
                body.data_type,
                body.data_type,
                raw,
            ),
        ).fetchone()["id"]
        return {
            **field_row(c, kind, type_id, field_id),
            "type_version": touch(c, kind, type_id),
        }

    @admin.put("/{type_id}/fields/{field_id}")
    def update_field(
        type_id: int,
        field_id: int,
        body: FieldDefinition,
        raw: JsonSource,
        version: Version,
        c: Database,
    ):
        type_locked(c, kind, type_id, version)
        existing = field_row(c, kind, type_id, field_id)
        c.execute(
            """UPDATE resource_type_fields SET name=%s,code=coalesce(%s,code),translations=%s,display_order=%s,required=%s,unique_values=%s,
                     max_length=%s,data_type=%s,default_value=resource_field_decode(%s,(%s::jsonb)->'default') WHERE id=%s""",
            (
                body.name,
                body.code,
                Jsonb(body.translations) if body.translations else None,
                field_position(c, kind, type_id, body.display_order, existing["display_order"]),
                body.required,
                body.unique_values if "unique_values" in body.model_fields_set else existing["unique_values"],
                body.max_length,
                body.data_type,
                body.data_type,
                raw,
                field_id,
            ),
        )
        return {
            **field_row(c, kind, type_id, field_id),
            "type_version": touch(c, kind, type_id),
        }

    @admin.put("/{type_id}/fields/{field_id}/position")
    def move_field(type_id: int, field_id: int, body: FieldPosition, version: Version, c: Database):
        type_locked(c, kind, type_id, version)
        existing = field_row(c, kind, type_id, field_id)
        target = field_position(c, kind, type_id, body.position, existing["display_order"])
        if target == existing["display_order"]:
            return {"type_version": version}
        c.execute("UPDATE resource_type_fields SET display_order=%s WHERE id=%s", (target, field_id))
        return {"type_version": touch(c, kind, type_id)}

    @admin.delete("/{type_id}/fields/{field_id}", status_code=204)
    def delete_field(type_id: int, field_id: int, version: Version, c: Database):
        type_locked(c, kind, type_id, version)
        existing = field_row(c, kind, type_id, field_id)
        c.execute("DELETE FROM resource_type_fields WHERE id=%s", (field_id,))
        c.execute(
            """UPDATE resource_type_fields SET display_order=display_order-1
               WHERE kind=%s AND type_id=%s AND display_order>%s""",
            (kind, type_id, existing["display_order"]),
        )
        touch(c, kind, type_id)

    @admin.post("/{type_id}/fields/{field_id}/choices", status_code=201)
    def create_choice(
        type_id: int,
        field_id: int,
        body: ChoiceDefinition,
        version: Version,
        c: Database,
    ):
        type_locked(c, kind, type_id, version)
        field_row(c, kind, type_id, field_id)
        row = c.execute(
            """INSERT INTO resource_field_choices(field_id,name,translations,display_order)
            VALUES (%s,%s,%s,%s) RETURNING id,name,translations,display_order""",
            (
                field_id,
                body.name,
                Jsonb(body.translations) if body.translations else None,
                body.display_order,
            ),
        ).fetchone()
        return {**row, "type_version": touch(c, kind, type_id)}

    @admin.put("/{type_id}/fields/{field_id}/choices/{choice_id}")
    def update_choice(
        type_id: int,
        field_id: int,
        choice_id: int,
        body: ChoiceDefinition,
        version: Version,
        c: Database,
    ):
        type_locked(c, kind, type_id, version)
        field_row(c, kind, type_id, field_id)
        row = c.execute(
            """UPDATE resource_field_choices SET name=%s,translations=%s,display_order=%s
            WHERE field_id=%s AND id=%s RETURNING id,name,translations,display_order""",
            (
                body.name,
                Jsonb(body.translations) if body.translations else None,
                body.display_order,
                field_id,
                choice_id,
            ),
        ).fetchone()
        if row is None:
            raise HTTPException(404, detail="Choice not found")
        return {**row, "type_version": touch(c, kind, type_id)}

    @admin.delete("/{type_id}/fields/{field_id}/choices/{choice_id}", status_code=204)
    def delete_choice(
        type_id: int, field_id: int, choice_id: int, version: Version, c: Database
    ):
        type_locked(c, kind, type_id, version)
        field_row(c, kind, type_id, field_id)
        if not c.execute(
            "DELETE FROM resource_field_choices WHERE field_id=%s AND id=%s",
            (field_id, choice_id),
        ).rowcount:
            raise HTTPException(404, detail="Choice not found")
        touch(c, kind, type_id)

    @admin.get("/{type_id}/role-options")
    def role_options(
        type_id: int,
        request: Request,
        c: Database,
        q: str = "",
        limit: PageSize = 25,
        offset: Offset = 0,
        descending: bool = False,
        scope: Literal["all", "granted", "available"] = "all",
    ):
        read_type(type_id, c)
        source = """SELECT r.id,r.code,r.name,r.translations,'role'::text AS principal_type,
                    g.role_id IS NOT NULL AS can_see,coalesce(g.can_use,false) AS can_use
                    FROM roles r LEFT JOIN resource_type_role_grants g
                    ON g.role_id=r.id AND g.kind=%s AND g.type_id=%s"""
        args = (kind, type_id)
        if scope != "all":
            source += " WHERE g.role_id IS " + ("NOT NULL" if scope == "granted" else "NULL")
            labels = localized_labels(c, "webui.render_principals.label.everyone_8d69f084")
            source += """ UNION ALL SELECT NULL::bigint,NULL::text,'Everyone',%s::jsonb,'everyone',
                      g.type_id IS NOT NULL,coalesce(g.can_use,false) FROM (VALUES (1)) AS singleton(n)
                      LEFT JOIN resource_type_role_grants g ON g.kind=%s AND g.type_id=%s AND g.role_id IS NULL
                      WHERE g.type_id IS """ + ("NOT NULL" if scope == "granted" else "NULL")
            args += (Jsonb({tag: {"name": text} for tag, text in labels.items()}), kind, type_id)
        return definition_page(c, request, source, args, "name", limit, offset, q.strip(), None, True,
                               descending, search_columns=("code", "name"), pin_everyone=scope != "all")

    def check_policy_custody(c, type_id):
        level = c.execute(
            f"""SELECT l.id FROM security_levels l WHERE EXISTS
            (SELECT FROM {table} r WHERE r.security_level_id=l.id AND r.type_id=%s)
            ORDER BY l.level_number DESC LIMIT 1""",
            (type_id,),
        ).fetchone()
        if level:
            check_custodian(c, level["id"])

    @admin.put("/{type_id}/role-grants/{role_id}")
    def set_role_grant(
        type_id: int, role_id: int | Literal["everyone"], body: RoleGrant, version: Version, c: Database
    ):
        type_locked(c, kind, type_id, version)
        if body.can_use and not body.can_see:
            raise HTTPException(422, detail="Use requires See for the same role")
        check_policy_custody(c, type_id)
        role_id = None if role_id == "everyone" else role_id
        if not body.can_see:
            c.execute(
                "DELETE FROM resource_type_role_grants WHERE kind=%s AND type_id=%s AND role_id IS NOT DISTINCT FROM %s",
                (kind, type_id, role_id),
            )
        else:
            c.execute(
                """INSERT INTO resource_type_role_grants(kind,type_id,role_id,can_use) VALUES(%s,%s,%s,%s)
                         ON CONFLICT(kind,type_id,role_id) DO UPDATE SET can_use=excluded.can_use
                         WHERE resource_type_role_grants.can_use IS DISTINCT FROM excluded.can_use""",
                (kind, type_id, role_id, body.can_use),
            )
        return {"version": touch(c, kind, type_id)}

    @admin.post("/{type_id}/role-grants")
    def add_role_grants(type_id: int, body: Annotated[list[NewRoleGrant], Field(min_length=1)],
                        version: Version, c: Database):
        type_locked(c, kind, type_id, version)
        ids = [None if grant.role_id == "everyone" else grant.role_id for grant in body]
        if len(set(ids)) != len(ids):
            raise HTTPException(422, detail="Select each role only once")
        check_policy_custody(c, type_id)
        inserted = c.execute(
            """INSERT INTO resource_type_role_grants(kind,type_id,role_id,can_use)
               SELECT %s,%s,g.role_id,g.can_use
               FROM unnest(%s::bigint[],%s::boolean[]) AS g(role_id,can_use)
               WHERE g.role_id IS NULL OR EXISTS (SELECT FROM roles r WHERE r.id=g.role_id)
               ON CONFLICT (kind,type_id,role_id) DO NOTHING""",
            (kind, type_id, ids, [grant.can_use for grant in body]),
        ).rowcount
        if inserted != len(ids):
            # Raising inside the request transaction rolls back the entire batch.
            raise HTTPException(409, detail="One or more roles are no longer available")
        return {"version": touch(c, kind, type_id)}

    @admin.get("/{type_id}/role-grants")
    def grants(type_id: int, c: Database, limit: PageSize = 25, offset: Offset = 0):
        read_type(type_id, c)
        # This legacy bulk interface reads and replaces named roles only.
        return c.execute(
            """SELECT role_id,can_use FROM resource_type_role_grants WHERE kind=%s AND type_id=%s AND role_id IS NOT NULL
                            ORDER BY role_id LIMIT %s OFFSET %s""",
            (kind, type_id, limit, offset),
        ).fetchall()

    @admin.put("/{type_id}/role-grants")
    def replace_grants(type_id: int, body: TypeGrants, version: Version, c: Database):
        type_locked(c, kind, type_id, version)
        if not body.use_role_ids <= body.see_role_ids:
            raise HTTPException(422, detail="Use requires See for the same role")
        check_policy_custody(c, type_id)
        c.execute(
            """DELETE FROM resource_type_role_grants WHERE kind=%s AND type_id=%s
                     AND role_id IS NOT NULL AND NOT (role_id=ANY(%s::bigint[]))""",
            (kind, type_id, list(body.see_role_ids)),
        )
        c.execute(
            """INSERT INTO resource_type_role_grants(kind,type_id,role_id,can_use)
            SELECT %s,%s,id,id=ANY(%s::bigint[]) FROM unnest(%s::bigint[]) id
            ON CONFLICT (kind,type_id,role_id) DO UPDATE SET can_use=excluded.can_use
            WHERE resource_type_role_grants.can_use IS DISTINCT FROM excluded.can_use""",
            (kind, type_id, list(body.use_role_ids), sorted(body.see_role_ids)),
        )
        return {"version": touch(c, kind, type_id)}

    return options, admin


router = APIRouter()
for resource_kind in ("aggregation", "record"):
    for routes in catalogue(resource_kind):
        router.include_router(routes)
