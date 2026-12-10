"""Build and publish a Site hierarchy."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import Field

from .concurrency import expected_version
from .continuity_lock import acquire_continuity_shared_lock
from .operation_policy import operation_policy
from .physical_spaces import Database, HierarchyCreate, Name, SpaceType, _detail, _lock_node, _require_admin
from .schemas import ApiModel
from .space_commands import SpaceCommand


router = APIRouter(prefix="/api/v1/physical-spaces/sites", tags=["physical spaces"])
PREFIX = {"building":"BL", "floor":"F", "room":"RM", "bay":"BY", "row":"RW", "shelf":"SH", "slot":"SL"}


class WizardInputs(ApiModel):
    children_per_parent: dict[SpaceType, Annotated[int, Field(strict=True, gt=0, le=2147483647)]]
    security_level_id: int = Field(gt=0)
    hierarchy_version: int = Field(gt=0)


def _setup(connection, site_id):
    _require_admin(connection, site_id)
    site = _detail(connection,site_id)
    hierarchy = connection.execute(
        "SELECT version,levels FROM space_hierarchies WHERE id=%s FOR SHARE", (site["hierarchy_id"],),
    ).fetchone()
    return site, hierarchy


def _check_empty(connection, site_id):
    if connection.execute("SELECT id FROM spaces WHERE parent_id=%s LIMIT 1", (site_id,)).fetchone():
        raise HTTPException(409, detail="This Site already has sub-spaces")


@router.get("/{site_id}/wizard")
@operation_policy("resource_scoped", "spaces.administer")
def start_wizard(site_id: int, connection: Database):
    site, hierarchy = _setup(connection, site_id)
    _check_empty(connection, site_id)
    return {"site":site, "hierarchy_version":hierarchy["version"], "levels":hierarchy["levels"][1:]}


def _review(connection, site, hierarchy, payload, version):
    _check_empty(connection,site["id"])
    levels = hierarchy["levels"][1:]
    if version != site["version"] or payload.hierarchy_version != hierarchy["version"]:
        raise HTTPException(412, detail="The Site or its hierarchy has changed")
    if not levels or set(levels) != payload.children_per_parent.keys():
        raise HTTPException(422, detail="Enter a count for each descendant type in the hierarchy")
    if not connection.execute(
        """SELECT child.id FROM security_levels child JOIN security_levels parent ON parent.id=%s
           WHERE child.id=%s AND child.level_number<=parent.level_number""",
        (site["security_level_id"],payload.security_level_id),
    ).fetchone():
        raise HTTPException(422, detail="Select a security level within the Site ceiling")
    totals = {}
    terminal_count = 1
    first = last = site["full_address"]
    for level in levels:
        count = payload.children_per_parent[level]
        terminal_count *= count
        totals[level] = terminal_count
        first += f"/{PREFIX[level]}01"
        last += f"/{PREFIX[level]}{count:02d}"
    settings = site["site_settings"]
    capacity = settings["box_limit"] if levels[-1] == "slot" else settings["terminal_limit"]
    return {"levels":levels, "totals":totals, "total":sum(totals.values()), "terminal_count":terminal_count,
            "slot_count":totals.get("slot",0), "aggregation_capacity":terminal_count * capacity if capacity else None,
            "example_addresses":[first,last] if first != last else [first], "settings":settings,
            "security_level_id":payload.security_level_id, "children_per_parent":payload.children_per_parent}


def _preview_addresses(site_address, review, offset, limit):
    """Calculate one page of proposed addresses without building the tree."""
    addresses = []
    counts = review["children_per_parent"]
    for depth, level in enumerate(review["levels"], 1):
        total = review["totals"][level]
        if offset >= total:
            offset -= total
            continue
        for index in range(offset, min(total, offset + limit - len(addresses))):
            parts = []
            for ancestor in reversed(review["levels"][:depth]):
                index, position = divmod(index, counts[ancestor])
                parts.append(f"{PREFIX[ancestor]}{position + 1:02d}")
            addresses.append("/".join([site_address, *reversed(parts)]))
        if len(addresses) == limit:
            break
        offset = 0
    return addresses


@router.post("/{site_id}/wizard/preview")
@operation_policy("resource_scoped", "spaces.administer")
def preview_wizard(site_id: int, payload: WizardInputs, connection: Database, version: int = Depends(expected_version),
                   offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=50)):
    site, hierarchy = _setup(connection,site_id)
    review = _review(connection,site,hierarchy,payload,version)
    review["addresses"] = _preview_addresses(site["full_address"], review, offset, limit)
    review["has_more"] = offset + limit < review["total"]
    return review


@router.post("/{site_id}/wizard/confirm", status_code=201)
@operation_policy("resource_scoped", "spaces.administer")
def generate_spaces(site_id: int, payload: WizardInputs, connection: Database,
                    command_id: Annotated[UUID, Header(alias="Idempotency-Key")],
                    version: int = Depends(expected_version)):
    site, hierarchy = _setup(connection,site_id)
    command = SpaceCommand(connection, command_id, "generate_spaces",
                           {**payload.model_dump(mode="json"),"site_id":site_id,"site_version":version})
    if command.previous is not None:
        return command.previous
    review = _review(connection,site,hierarchy,payload,version)
    parent_type = "site"
    for level in review["levels"]:
        connection.execute(
            """INSERT INTO spaces(hierarchy_id,parent_id,space_type,code,name,storage_order,security_level_id)
               SELECT parent.hierarchy_id,parent.id,%(level)s,
                      %(prefix)s || lpad(n::text,greatest(2,length(n::text)),'0'),
                      %(name)s || ' ' || n,n,%(security)s
               FROM spaces parent CROSS JOIN generate_series(1,%(count)s) n
               WHERE parent.site_id=%(site)s AND parent.space_type=%(parent)s
               ORDER BY parent.id,n""",
            {"level":level, "prefix":PREFIX[level], "name":level.title(), "security":payload.security_level_id,
             "count":payload.children_per_parent[level], "parent":parent_type, "site":site_id},
        )
        parent_type = level
    result = {"site_id":site_id, "created":review["total"], "totals":review["totals"]}
    command.finish(result)
    return result


@router.post("/{site_id}/publish")
@operation_policy("resource_scoped", "spaces.administer")
def publish_site(site_id: int, connection: Database, version: int = Depends(expected_version)):
    site = _lock_node(connection,site_id,version)
    if site["space_type"] != "site":
        raise HTTPException(404, detail="Site not found")
    if site["publication"] == "draft":
        connection.execute("""UPDATE space_sites SET publication='published',published_at=clock_timestamp(),
                                  published_by=current_user_id() WHERE id=%s""", (site_id,))
        connection.execute("UPDATE spaces SET version=version+1 WHERE id=%s", (site_id,))
    return _detail(connection,site_id)


class HierarchyEdit(HierarchyCreate):
    deactivated: bool
    deactivation_reason: Name | None = None


def _template_review(connection,site_id,payload,version, *, writing=False):
    if writing:
        acquire_continuity_shared_lock(connection)
    if not connection.execute("SELECT space_site_access(%s,'spaces.administer') AS ok",(site_id,)).fetchone()["ok"]:
        raise HTTPException(404,detail="Site not found")
    hierarchy = connection.execute(
        """SELECT h.* FROM space_hierarchies h JOIN spaces s ON s.hierarchy_id=h.id
           WHERE s.id=%s AND s.space_type='site'""", (site_id,),
    ).fetchone()
    if hierarchy is None:
        raise HTTPException(404,detail="Site not found")
    if writing:
        connection.execute("""SELECT id FROM spaces WHERE hierarchy_id=%s AND space_type='site'
                              ORDER BY id FOR UPDATE""",(hierarchy["id"],)).fetchall()
        hierarchy = connection.execute("SELECT * FROM space_hierarchies WHERE id=%s FOR UPDATE",(hierarchy["id"],)).fetchone()
        if hierarchy is None or not connection.execute(
            "SELECT space_site_access(%s,'spaces.administer') AS ok", (site_id,),
        ).fetchone()["ok"]:
            raise HTTPException(404,detail="Site not found")
    if hierarchy["version"]!=version:
        raise HTTPException(412,detail="The hierarchy has changed")
    if connection.execute(
        """SELECT s.id FROM spaces s WHERE s.hierarchy_id=%s AND s.space_type='site' AND NOT EXISTS(
              SELECT FROM space_site_grants g JOIN user_role_assignments a ON a.role_id=g.role_id
              WHERE a.user_id=current_user_id() AND a.valid_from<=now() AND (a.valid_until IS NULL OR a.valid_until>now())
                AND role_effectively_active(a.role_id) AND g.site_id=s.id AND g.permission_code='spaces.administer')
           LIMIT 1""", (hierarchy["id"],),
    ).fetchone():
        raise HTTPException(403,detail="Site administration is required at each Site in this hierarchy")
    effects = connection.execute(
        """SELECT space_template_valid(%(levels)s) AS valid,
           count(*) FILTER (WHERE s.space_type='site') AS sites,
           count(*) FILTER (WHERE s.parent_id IS NOT NULL) AS descendants,
           count(*) FILTER (WHERE array_position(%(levels)s,s.space_type) IS NULL OR
             (s.parent_id IS NOT NULL AND parent.space_type IS DISTINCT FROM (%(levels)s::text[])[array_position(%(levels)s,s.space_type)-1])) AS incompatible,
           count(*) FILTER (WHERE cfg.box_usage='not_used' AND 'slot'=ANY(%(levels)s)) AS incompatible_sites,
           EXISTS(SELECT FROM space_hierarchies WHERE lower(code)=lower(%(code)s) AND id<>%(id)s) AS duplicate
           FROM spaces s LEFT JOIN spaces parent ON parent.id=s.parent_id LEFT JOIN space_sites cfg ON cfg.id=s.id
           WHERE s.hierarchy_id=%(id)s""", {"levels":payload.levels,"code":payload.code,"id":hierarchy["id"]},
    ).fetchone()
    effects["can_save"] = bool(effects["valid"] and not effects["duplicate"] and not effects["incompatible"]
                         and not effects["incompatible_sites"] and (not payload.deactivated or payload.deactivation_reason))
    return hierarchy,effects


@router.post("/{site_id}/hierarchy/preview")
@operation_policy("resource_scoped","spaces.administer",conditional_resource_authorization={"hierarchy":"Administer each Site in the hierarchy"})
def preview_hierarchy(site_id:int,payload:HierarchyEdit,connection:Database,version:int=Depends(expected_version)):
    return _template_review(connection,site_id,payload,version)[1]


@router.put("/{site_id}/hierarchy")
@operation_policy("resource_scoped","spaces.administer",conditional_resource_authorization={"hierarchy":"Administer each Site in the hierarchy"})
def edit_hierarchy(site_id:int,payload:HierarchyEdit,connection:Database,version:int=Depends(expected_version)):
    hierarchy,effects = _template_review(connection,site_id,payload,version,writing=True)
    if not effects["can_save"]:
        raise HTTPException(409,detail="The hierarchy change conflicts with existing spaces or Site settings")
    if any(hierarchy[field]!=value for field,value in payload.model_dump().items()):
        connection.execute("""UPDATE space_hierarchies SET code=%(code)s,name=%(name)s,levels=%(levels)s,
            deactivated=%(deactivated)s,deactivation_reason=%(deactivation_reason)s WHERE id=%(id)s""",
            {**payload.model_dump(),"id":hierarchy["id"]})
    return _detail(connection,site_id)
