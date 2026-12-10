"""Manage physical spaces and Site permissions."""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from psycopg import Connection
from psycopg.types.json import Jsonb
from pydantic import Field, StringConstraints, model_validator

from .authorization_policy import require_global_privilege
from .concurrency import expected_version
from .continuity_lock import acquire_continuity_shared_lock
from .database import get_connection
from .operation_policy import operation_policy
from .schemas import ApiModel
from .space_commands import SpaceCommand


router = APIRouter(prefix="/api/v1/physical-spaces", tags=["physical spaces"])
Database = Annotated[Connection, Depends(get_connection, scope="function")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, pattern="^[^/]+$")]
SpaceType = Literal["site", "building", "floor", "room", "bay", "row", "shelf", "slot"]
SitePermission = Literal[
    "spaces.view", "spaces.administer", "aggregation.location.change",
    "physical_requests.manage", "physical_requests.approve", "physical_requests.fulfil",
    "physical_requests.view_all",
]


class HierarchyCreate(ApiModel):
    code: Code
    name: Name
    levels: list[SpaceType] = Field(min_length=1, max_length=8)


class SpaceFields(ApiModel):
    code: Code
    name: Name
    security_level_id: int = Field(gt=0)
    storage_order: int = Field(gt=0)
    description: str | None = None
    deactivated: bool = False
    deactivation_reason: Name | None = None


class SiteSettings(ApiModel):
    address: Name
    telephone: Name
    contact_user_id: int = Field(gt=0)
    box_usage: Literal["required", "optional", "not_used"]
    box_limit: int = Field(default=4, gt=0)
    terminal_limit: int | None = Field(default=None, gt=0)
    loan_days: int = Field(default=4, gt=0)
    reminder_days_before: list[Annotated[int, Field(ge=0)]] = Field(default_factory=lambda: [3, 1, 0])
    overdue_reminder_days: int = Field(default=1, gt=0)
    escalation_days: int = Field(default=7, gt=0)


class SiteCreate(SpaceFields, SiteSettings):
    hierarchy: HierarchyCreate | None = None
    hierarchy_id: int | None = Field(default=None, gt=0)
    creating_role_id: int = Field(gt=0)

    @model_validator(mode="after")
    def select_hierarchy(self):
        if (self.hierarchy is None) == (self.hierarchy_id is None):
            raise ValueError("Select an existing hierarchy or supply a new hierarchy.")
        return self


_SPACE_FIELDS = """
    s.id,s.hierarchy_id,s.site_id,s.parent_id,s.space_type,s.code,s.name,s.description,
    s.storage_order,s.security_level_id,s.deactivated,s.deactivation_reason,s.version,
    site.publication,h.levels,space_full_address(s.id) AS full_address
"""
_SPACE_FROM = """
    FROM spaces s JOIN space_sites site ON site.id=s.site_id
    JOIN space_hierarchies h ON h.id=s.hierarchy_id
"""
_VISIBLE = """
    (space_site_access(site.id,'spaces.administer') OR
        (site.publication='published' AND space_site_access(site.id,'spaces.view')))
"""


def _require_admin(connection, site_id):
    # Serialize Site edits and grant changes before checking the current grants.
    acquire_continuity_shared_lock(connection)
    row = connection.execute(
        """SELECT id FROM spaces WHERE id=%s AND space_type='site'
           AND space_site_access(id,'spaces.administer') FOR UPDATE""", (site_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, detail="Site not found")
    if not connection.execute(
        "SELECT space_site_access(%s,'spaces.administer') AS allowed", (site_id,),
    ).fetchone()["allowed"]:
        raise HTTPException(404, detail="Site not found")


@router.post("/sites/{site_id}/boxes", status_code=201)
@operation_policy("resource_scoped", "spaces.administer")
def register_box(site_id: int, connection: Database,
                 command_id: Annotated[UUID, Header(alias="Idempotency-Key")]):
    _require_admin(connection, site_id)
    command = SpaceCommand(connection, command_id, "register_box", {"site_id": site_id})
    if command.previous is not None:
        box = connection.execute(
            "SELECT * FROM physical_boxes WHERE id=%s AND site_id=%s",
            (command.previous["box_id"], site_id),
        ).fetchone()
        if box is None:
            raise HTTPException(404, detail="Box not found")
        return box
    box = connection.execute(
        "INSERT INTO physical_boxes(site_id) VALUES (%s) RETURNING *", (site_id,),
    ).fetchone()
    command.finish({"box_id": box["id"]})
    return box


@router.get("/sites/{site_id}/boxes")
@operation_policy("relationship_scoped")
def site_boxes(site_id: int, connection: Database, offset: int = Query(0, ge=0),
               limit: int = Query(50, ge=1, le=100)):
    rows = connection.execute(
        f"""SELECT b.* FROM space_sites site LEFT JOIN LATERAL (
                SELECT * FROM physical_boxes WHERE site_id=site.id AND replaced_by_id IS NULL
                AND current_space_id IS NULL AND assigned_space_id IS NULL
                ORDER BY id DESC LIMIT %s OFFSET %s
            ) b ON true WHERE site.id=%s AND {_VISIBLE} ORDER BY b.id DESC""",
        (limit+1, offset, site_id),
    ).fetchall()
    if not rows:
        raise HTTPException(404, detail="Site not found")
    boxes = rows if rows[0]["id"] is not None else []
    return {"items": boxes[:limit], "has_more": len(boxes)>limit}


@router.get("/sites/{site_id}/boxes/{box_id}")
@operation_policy("relationship_scoped")
def registered_box(site_id: int, box_id: int, connection: Database):
    row = connection.execute(
        f"""SELECT b.*,space_full_address(site.id) AS registration_address
            FROM physical_boxes b JOIN space_sites site ON site.id=b.site_id
            WHERE b.id=%s AND b.site_id=%s AND b.replaced_by_id IS NULL AND b.current_space_id IS NULL
              AND b.assigned_space_id IS NULL AND {_VISIBLE}""", (box_id, site_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, detail="Box not found")
    return row


@router.delete("/sites/{site_id}/boxes/{box_id}", status_code=204)
@operation_policy("resource_scoped", "spaces.administer")
def remove_unplaced_box(site_id: int, box_id: int, connection: Database,
                        command_id: Annotated[UUID, Header(alias="Idempotency-Key")]):
    _require_admin(connection, site_id)
    command = SpaceCommand(connection, command_id, "remove_unplaced_box", {"site_id": site_id, "box_id": box_id})
    if command.previous is None:
        removed = connection.execute(
            """DELETE FROM physical_boxes WHERE site_id=%s AND id=%s AND replaced_by_id IS NULL
               AND current_space_id IS NULL AND assigned_space_id IS NULL RETURNING id""", (site_id, box_id),
        ).fetchone()
        if removed is None:
            raise HTTPException(404, detail="Unplaced box not found")
        command.finish({"box_id": box_id})
    return Response(status_code=204)


def creating_profile(connection, role_id):
    eligible = connection.execute(
        """SELECT r.profile_id FROM roles r JOIN user_role_assignments a ON a.role_id=r.id
           JOIN users u ON u.id=a.user_id
           WHERE r.id=%s AND u.id=current_user_id() AND u.status='active'
             AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
             AND role_effectively_active(r.id) AND EXISTS (
                SELECT FROM profile_privileges pp JOIN privileges p ON p.id=pp.privilege_id
                WHERE pp.profile_id=r.profile_id AND p.code='spaces.administer')
           LIMIT 1""", (role_id,),
    ).fetchone()
    if eligible is None:
        raise HTTPException(403, detail="The selected role cannot create a Site")
    return eligible["profile_id"]


def insert_site(connection, payload, hierarchy_id, profile_id, translations=None):
    # A Site from an older schema has no translations column.
    column = ",translations" if translations is not None else ""
    parameter = ",%(translations)s" if translations is not None else ""
    fields = {**payload, "hierarchy_id": hierarchy_id, "translations": Jsonb(translations)}
    site_id = connection.execute(
        f"""INSERT INTO spaces(hierarchy_id,space_type,code,name,description,storage_order,
                              security_level_id,deactivated,deactivation_reason{column})
           VALUES (%(hierarchy_id)s,'site',%(code)s,%(name)s,%(description)s,%(storage_order)s,
                   %(security_level_id)s,%(deactivated)s,%(deactivation_reason)s{parameter}) RETURNING id""",
        fields,
    ).fetchone()["id"]
    connection.execute(
        """INSERT INTO space_sites(id,address,telephone,contact_user_id,box_usage,box_limit,terminal_limit,
                                   loan_days,reminder_days_before,overdue_reminder_days,escalation_days)
           VALUES (%(id)s,%(address)s,%(telephone)s,%(contact_user_id)s,%(box_usage)s,%(box_limit)s,%(terminal_limit)s,
                   %(loan_days)s,%(reminder_days_before)s,%(overdue_reminder_days)s,%(escalation_days)s)""",
        {**fields, "id": site_id},
    )
    connection.execute(
        """INSERT INTO space_site_grants(site_id,role_id,permission_code)
           SELECT %s,%s,sp.code FROM space_site_permissions sp
           JOIN profile_privileges pp ON pp.privilege_id=sp.privilege_id WHERE pp.profile_id=%s""",
        (site_id, payload["creating_role_id"], profile_id),
    )
    return site_id


@router.post("/sites", status_code=201, dependencies=[Depends(require_global_privilege("spaces.administer"))])
def create_site(
    payload: SiteCreate, connection: Database,
    command_id: UUID | None = Header(default=None, alias="Idempotency-Key"),
):
    acquire_continuity_shared_lock(connection)
    profile_id = creating_profile(connection, payload.creating_role_id)
    confirmation = SpaceCommand(connection, command_id, "create_site", payload.model_dump(mode="json"))
    if confirmation.previous is not None:
        return _detail(connection, confirmation.previous["site_id"])
    hierarchy_id = payload.hierarchy_id
    if payload.hierarchy is not None:
        h = payload.hierarchy
        hierarchy_id = connection.execute(
            "INSERT INTO space_hierarchies(code,name,levels) VALUES (%s,%s,%s) RETURNING id",
            (h.code, h.name, h.levels),
        ).fetchone()["id"]
    elif not connection.execute(
        "SELECT id FROM space_hierarchies WHERE id=%s FOR SHARE", (hierarchy_id,),
    ).fetchone():
        raise HTTPException(404, detail="Hierarchy not found")
    site_id = insert_site(connection,payload.model_dump(),hierarchy_id,profile_id)
    confirmation.finish({"site_id": site_id})
    return _detail(connection, site_id)


def _detail(connection, space_id):
    row = connection.execute(
        f"""SELECT {_SPACE_FIELDS},
            CASE WHEN s.space_type='site' THEN to_jsonb(site)-'id' END AS site_settings
            {_SPACE_FROM} WHERE s.id=%s AND {_VISIBLE}""", (space_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, detail="Space not found")
    return row


def _lock_node(connection, space_id, version):
    row = connection.execute("SELECT site_id FROM spaces WHERE id=%s AND id>0", (space_id,)).fetchone()
    if row is None:
        raise HTTPException(404, detail="Space not found")
    _require_admin(connection, row["site_id"])
    connection.execute("SELECT id FROM spaces WHERE id=%s FOR UPDATE", (space_id,))
    node = _detail(connection, space_id)
    if node["version"] != version:
        raise HTTPException(412, detail="The space has changed. Load its current values.")
    return node


class SpaceEdit(SpaceFields):
    site_settings: SiteSettings | None = None


@router.put("/nodes/{space_id}")
@operation_policy("resource_scoped", "spaces.administer")
def edit_space(space_id: int, payload: SpaceEdit, connection: Database,
               version: int = Depends(expected_version)):
    node = _lock_node(connection, space_id, version)
    if payload.site_settings is not None and node["space_type"] != "site":
        raise HTTPException(422, detail="Only a Site can have Site settings")
    fields = payload.model_dump(exclude={"site_settings"})
    settings = {}
    if payload.site_settings:
        settings = {key: node["site_settings"][key] for key in SiteSettings.model_fields}
        settings.update(payload.site_settings.model_dump(exclude_unset=True))
    settings_changed = any(node["site_settings"][key] != value for key, value in settings.items())
    if settings_changed or any(value != node[key] for key, value in fields.items()):
        changed = connection.execute(
            """UPDATE spaces SET code=%(code)s,name=%(name)s,description=%(description)s,
                      storage_order=%(storage_order)s,security_level_id=%(security_level_id)s,
                      deactivated=%(deactivated)s,deactivation_reason=%(deactivation_reason)s
               WHERE id=%(id)s AND version=%(version)s RETURNING id""",
            {**fields, "id":space_id, "version":version},
        ).fetchone()
        if changed is None:
            raise HTTPException(412, detail="The space has changed. Load its current values.")
        if settings_changed:
            connection.execute(
                """UPDATE space_sites SET address=%(address)s,telephone=%(telephone)s,
                           contact_user_id=%(contact_user_id)s,box_usage=%(box_usage)s,box_limit=%(box_limit)s,
                           terminal_limit=%(terminal_limit)s,loan_days=%(loan_days)s,
                           reminder_days_before=%(reminder_days_before)s,
                           overdue_reminder_days=%(overdue_reminder_days)s,escalation_days=%(escalation_days)s
                   WHERE id=%(id)s""", {**settings, "id":space_id},
            )
    return _detail(connection, space_id)


@router.post("/nodes/{space_id}/children", status_code=201)
@operation_policy("resource_scoped", "spaces.administer")
def add_child(space_id: int, payload: SpaceFields, connection: Database,
              version: int = Depends(expected_version),
              command_id: UUID | None = Header(default=None, alias="Idempotency-Key")):
    node = _lock_node(connection, space_id, version)
    inputs = {**payload.model_dump(mode="json"), "parent_id":space_id, "version":version}
    command = SpaceCommand(connection, command_id, "create_child", inputs)
    if command.previous is not None:
        return _detail(connection, command.previous["id"])
    levels = node["levels"]
    position = levels.index(node["space_type"]) + 1
    if position == len(levels):
        raise HTTPException(409, detail="This space is at the last level of its hierarchy")
    child = connection.execute(
        """INSERT INTO spaces(hierarchy_id,parent_id,space_type,code,name,description,storage_order,
                              security_level_id,deactivated,deactivation_reason)
           VALUES (%(hierarchy)s,%(parent_id)s,%(type)s,%(code)s,%(name)s,%(description)s,%(storage_order)s,
                   %(security_level_id)s,%(deactivated)s,%(deactivation_reason)s) RETURNING id""",
        {**inputs, "hierarchy":node["hierarchy_id"], "type":levels[position]},
    ).fetchone()
    command.finish(child)
    return _detail(connection, child["id"])


@router.delete("/nodes/{space_id}", status_code=204)
@operation_policy("resource_scoped", "spaces.administer")
def delete_space(space_id: int, connection: Database, version: int = Depends(expected_version)):
    _lock_node(connection, space_id, version)
    if connection.execute("SELECT id FROM spaces WHERE parent_id=%s LIMIT 1", (space_id,)).fetchone():
        raise HTTPException(409, detail="This space still has children")
    if connection.execute("SELECT id FROM physical_boxes WHERE site_id=%s LIMIT 1", (space_id,)).fetchone() is not None:
        raise HTTPException(409, detail={"message_key": "spaces.ui.site_has_boxes"})
    removed = connection.execute("DELETE FROM spaces WHERE id=%s AND version=%s RETURNING id",
                                 (space_id,version)).fetchone()
    if removed is None:
        raise HTTPException(412, detail="The space has changed. Load its current values.")
    return Response(status_code=204)


@router.get("/nodes/{space_id}")
@operation_policy("relationship_scoped")
def space_detail(space_id: int, connection: Database):
    node = _detail(connection, space_id)
    details = connection.execute(
        """WITH RECURSIVE ancestors AS (
               SELECT id,parent_id,deactivated,deactivation_reason,0 AS distance FROM spaces WHERE id=%(id)s
               UNION ALL SELECT p.id,p.parent_id,p.deactivated,p.deactivation_reason,a.distance+1
               FROM spaces p JOIN ancestors a ON a.parent_id=p.id
           ), descendants AS (
               SELECT id,space_type FROM spaces WHERE id=%(id)s
               UNION ALL SELECT c.id,c.space_type FROM spaces c JOIN descendants d ON c.parent_id=d.id
           )
           SELECT h.name AS hierarchy_name,h.code AS hierarchy_code,h.version AS hierarchy_version,
                  h.deactivated AS hierarchy_deactivated,h.deactivation_reason AS hierarchy_reason,
                  sec.name AS security_name,contact.name AS contact_name,
                  (SELECT deactivation_reason FROM ancestors WHERE deactivated ORDER BY distance LIMIT 1) AS inactive_reason,
                  (SELECT count(*) FROM descendants WHERE space_type='slot') AS slot_count,
                  (SELECT count(*) FROM descendants WHERE space_type=h.levels[cardinality(h.levels)]) AS terminal_count,
                  (SELECT max(completed_at) FROM physical_scan_sessions inv WHERE inv.space_id=%(id)s AND inv.action='inventory'
                      AND inv.step='done' AND NOT (inv.incomplete OR inv.limited OR inv.manifest_changed)) AS last_inventory,
                  cfg.terminal_limit,space_site_access(cfg.id,'spaces.administer') AS can_administer,
                  space_site_access(cfg.id,'aggregation.location.change') AS can_move,
                  EXISTS(SELECT FROM spaces WHERE parent_id=%(id)s) AS has_children
           FROM space_sites cfg JOIN space_hierarchies h ON h.id=%(hierarchy)s
           JOIN security_levels sec ON sec.id=%(security)s JOIN users contact ON contact.id=cfg.contact_user_id
           WHERE cfg.id=%(site)s""",
        {"id":space_id,"site":node["site_id"],"hierarchy":node["hierarchy_id"],"security":node["security_level_id"]},
    ).fetchone()
    from .physical_placement import visible_measures
    measures=visible_measures(connection,space_id)
    return {**node, **details, **measures}


@router.get("/nodes/{space_id}/history")
@operation_policy("relationship_scoped")
def space_history(space_id: int, connection: Database, limit: int = Query(50, ge=1, le=100),
                  offset: int = Query(0, ge=0)):
    node = _detail(connection, space_id)
    admin = connection.execute("SELECT space_site_access(%s,'spaces.administer') AS allowed",
                               (node["site_id"],)).fetchone()["allowed"]
    rows = connection.execute(
        """SELECT id,occurred_at,operation,actor_name,actor_user_id,entity_type,changed_fields,
                  coalesce(after_state,before_state)->>'full_address' AS address,
                  CASE WHEN operation='INVENTORY_COMPLETED' AND %(admin)s THEN metadata->>'scan_session_id' END AS survey,
                  coalesce(before_state,metadata->'old') AS before_state,coalesce(after_state,metadata->'new') AS after_state,
                  CASE WHEN operation='RESOURCE_LOCATION_CHANGED' OR entity_type='physical_box' THEN metadata->>'movement_reason' END AS movement_reason
           FROM event_history WHERE (entity_type IN ('space','space_site') AND entity_id=%(id)s)
           OR (entity_type='space_hierarchy' AND entity_id=%(hierarchy)s AND %(root)s)
           OR (entity_type='physical_box' AND (
               (%(root)s AND %(site)s IN (before_state->>'site_id',after_state->>'site_id',
                   before_state->>'current_site_id',after_state->>'current_site_id',before_state->>'assigned_site_id',after_state->>'assigned_site_id'))
               OR %(site)s IN (before_state->>'current_space_id',after_state->>'current_space_id',before_state->>'assigned_space_id',after_state->>'assigned_space_id'))
               AND physical_event_sites_visible(before_state,after_state))
           OR (entity_type='aggregation' AND operation='RESOURCE_LOCATION_CHANGED'
               AND ((%(root)s AND %(site)s IN (metadata->'old'->>'current_site_id',metadata->'old'->>'assigned_site_id',
                   metadata->'new'->>'current_site_id',metadata->'new'->>'assigned_site_id'))
                   OR %(site)s IN (metadata->'old'->>'effective_current_space_id',metadata->'old'->>'effective_assigned_space_id',
                   metadata->'new'->>'effective_current_space_id',metadata->'new'->>'effective_assigned_space_id'))
               AND current_user_can_view_event_resource(entity_type,entity_id,metadata->'old',metadata->'new'))
           OR (entity_type='space_site_grant' AND %(admin)s AND
               coalesce(after_state,before_state)->>'site_id'=%(site)s)
           ORDER BY occurred_at DESC,id DESC LIMIT %(limit)s OFFSET %(offset)s""",
        {"id":space_id, "site":str(space_id), "admin":admin,"hierarchy":node["hierarchy_id"],
         "root":node["space_type"]=="site", "limit":limit+1, "offset":offset},
    ).fetchall()
    return {"items":rows[:limit],"has_more":len(rows)>limit}


@router.get("/setup-options/{kind}", dependencies=[Depends(require_global_privilege("spaces.administer"))])
@operation_policy("resource_scoped", "spaces.administer", conditional_resource_authorization={
    "site_id":"Require Site administration for an existing Site or a role grant selector"})
def setup_options(kind: Literal["hierarchies","contacts","security","creating-roles","roles"],
                  connection: Database, q: str = "", selected_id: int | None = Query(None, gt=0),
                  site_id: int | None = Query(None, gt=0), limit: int = Query(25, ge=1, le=100),
                  offset: int = Query(0, ge=0)):
    if kind == "roles" or site_id is not None:
        if site_id is None:
            raise HTTPException(422, detail="Select a Site")
        if not connection.execute("SELECT space_site_access(%s,'spaces.administer') AS ok",(site_id,)).fetchone()["ok"]:
            raise HTTPException(404, detail="Site not found")
    sources = {
        "hierarchies":"SELECT id,name,code FROM space_hierarchies",
        "contacts":"SELECT id,name,email AS code FROM users",
        "security":"SELECT id,name,code FROM security_levels",
        "roles":"SELECT id,name,code FROM roles",
        "creating-roles":"""SELECT r.id,r.name,r.code FROM roles r WHERE role_effectively_active(r.id)
            AND EXISTS(SELECT FROM user_role_assignments a WHERE a.role_id=r.id AND a.user_id=current_user_id()
                       AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now()))
            AND EXISTS(SELECT FROM profile_privileges pp JOIN privileges p ON p.id=pp.privilege_id
                       WHERE pp.profile_id=r.profile_id AND p.code='spaces.administer')""",
    }
    rows = connection.execute(
        f"""SELECT id,name,code FROM ({sources[kind]}) options
            WHERE (%(id)s::bigint IS NULL OR id=%(id)s)
            AND (name ILIKE %(pattern)s OR code ILIKE %(pattern)s)
            ORDER BY lower(name),id LIMIT %(limit)s OFFSET %(offset)s""",
        {"id":selected_id, "pattern":"%"+q.strip().replace("\\","\\\\").replace("%","\\%").replace("_","\\_")+"%",
         "limit":limit+1, "offset":offset},
    ).fetchall()
    return {"items":rows[:limit],"has_more":len(rows)>limit}


_ALLOWED_ROOTS = """WITH effective_roles AS MATERIALIZED (
                    SELECT DISTINCT a.role_id FROM user_role_assignments a
                    WHERE a.user_id=current_user_id() AND a.valid_from<=now()
                      AND (a.valid_until IS NULL OR a.valid_until>now()) AND role_effectively_active(a.role_id)
                ), global_access AS MATERIALIZED (
                    SELECT user_has_global_privilege(current_user_id(),'spaces.administer') AS admin,
                           user_has_global_privilege(current_user_id(),'spaces.view') AS view_spaces
                ), allowed_sites AS (
                    SELECT g.site_id,bool_or(g.permission_code='spaces.administer' AND ga.admin) AS admin,
                           bool_or(g.permission_code='spaces.view' AND ga.view_spaces) AS view_spaces
                    FROM space_site_grants g JOIN effective_roles r USING(role_id)
                    CROSS JOIN global_access ga WHERE g.permission_code IN ('spaces.administer','spaces.view')
                    GROUP BY g.site_id
                )"""


@router.get("/nodes")
@operation_policy("relationship_scoped")
def space_branch(
    connection: Database, parent_id: int | None = Query(default=None, gt=0),
    anchor_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0),
):
    params = {"limit":limit+1,"offset":offset}
    if parent_id is None:
        cte = _ALLOWED_ROOTS
        scope = """JOIN allowed_sites scope ON scope.site_id=s.id WHERE s.space_type='site'
                   AND (scope.admin OR (site.publication='published' AND scope.view_spaces))"""
    else:
        parent = _detail(connection,parent_id)
        cte = f"WITH allowed AS MATERIALIZED (SELECT id FROM space_sites site WHERE site.id=%(site)s AND {_VISIBLE})"
        scope = "JOIN allowed ON allowed.id=s.site_id WHERE s.parent_id=%(parent)s"
        params.update(parent=parent_id,site=parent["site_id"])
    if anchor_id is not None:
        anchor = _detail(connection,anchor_id)
        if anchor["parent_id"] != parent_id:
            raise HTTPException(404,detail="Space not found in this branch")
        preceding = connection.execute(
            f"{cte} SELECT count(*) AS n {_SPACE_FROM} {scope} AND (s.storage_order,s.id)<(%(order)s,%(anchor)s)",
            {**params,"order":anchor["storage_order"],"anchor":anchor_id},
        ).fetchone()["n"]
        params["offset"] = preceding // limit * limit
    rows = connection.execute(
        f"""{cte} SELECT {_SPACE_FIELDS} {_SPACE_FROM} {scope}
            ORDER BY s.storage_order,s.id LIMIT %(limit)s OFFSET %(offset)s""",params,
    ).fetchall()
    return {"items": rows[:limit], "has_more": len(rows) > limit, "offset":params["offset"]}


@router.get("/sites/{site_id}/grants")
@operation_policy("resource_scoped", "spaces.administer")
def site_grants(
    site_id: int, connection: Database, limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    if not connection.execute(
        "SELECT space_site_access(%s,'spaces.administer') AS allowed", (site_id,),
    ).fetchone()["allowed"]:
        raise HTTPException(404, detail="Site not found")
    rows = connection.execute(
        """SELECT role_id,permission_code,r.name AS role_name FROM space_site_grants g JOIN roles r ON r.id=g.role_id WHERE g.site_id=%s
           ORDER BY role_id,permission_code LIMIT %s OFFSET %s""", (site_id, limit+1, offset),
    ).fetchall()
    return {"items": rows[:limit], "has_more": len(rows)>limit}


@router.put("/sites/{site_id}/grants/{role_id}/{permission}", status_code=204)
@operation_policy("resource_scoped", "spaces.administer")
def grant_site_permission(site_id: int, role_id: int, permission: SitePermission, connection: Database):
    _require_admin(connection, site_id)
    connection.execute(
        """INSERT INTO space_site_grants(site_id,role_id,permission_code)
           VALUES (%s,%s,%s) ON CONFLICT (site_id,role_id,permission_code) DO NOTHING""",
        (site_id, role_id, permission),
    )
    return Response(status_code=204)


@router.delete("/sites/{site_id}/grants/{role_id}/{permission}", status_code=204)
@operation_policy("resource_scoped", "spaces.administer")
def revoke_site_permission(site_id: int, role_id: int, permission: SitePermission, connection: Database):
    _require_admin(connection, site_id)
    connection.execute(
        "DELETE FROM space_site_grants WHERE site_id=%s AND role_id=%s AND permission_code=%s",
        (site_id, role_id, permission),
    )
    connection.execute("SET CONSTRAINTS preserve_site_admin IMMEDIATE")
    return Response(status_code=204)
