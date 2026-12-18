"""Build and publish a Site hierarchy."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from psycopg.types.json import Jsonb
from pydantic import Field

from .concurrency import expected_version
from .operation_policy import operation_policy
from .physical_spaces import Database, SiteLevels, SpaceType, _detail, _lock_node, _require_admin
from .schemas import ApiModel
from .space_commands import SpaceCommand


router = APIRouter(prefix="/api/v1/physical-spaces/sites", tags=["physical spaces"])
PREFIX = {"building":"BL", "floor":"F", "room":"RM", "bay":"BY", "row":"RW", "shelf":"SH", "slot":"SL"}
SPACE_ANALYZE_THRESHOLD = 1000


def refresh_space_statistics(connection, inserted: int) -> None:
    """Update the Finder estimates once after a large load."""
    if inserted >= SPACE_ANALYZE_THRESHOLD:
        # Do not wait for another maintenance operation on the same table.
        connection.execute("ANALYZE (SKIP_LOCKED) public.spaces")


class WizardInputs(ApiModel):
    children_per_parent: dict[SpaceType, Annotated[int, Field(strict=True, gt=0, le=2147483647)]]
    security_level_id: int = Field(gt=0)
    hierarchy_version: int = Field(gt=0)


def _setup(connection, site_id, *, worker=False):
    _require_admin(connection, site_id, change_structure=not worker)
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


def _can_read_operation(connection, site_id):
    if not connection.execute(
        "SELECT space_site_access(%s,'spaces.administer') AS allowed", (site_id,),
    ).fetchone()["allowed"]:
        raise HTTPException(404, detail="Site not found")


@router.get("/{site_id}/wizard/status")
@operation_policy("resource_scoped", "spaces.administer")
def wizard_status(site_id: int, connection: Database, operation_id: UUID | None = None):
    _can_read_operation(connection, site_id)
    row = connection.execute(
        """SELECT id,state,level,processed,total,error_code,
                  CASE WHEN state='failed' THEN inputs END AS retry_inputs
           FROM space_operations WHERE kind='wizard' AND site_id=%s AND (%s::uuid IS NULL OR id=%s)
           ORDER BY requested_at DESC,id DESC LIMIT 1""", (site_id, operation_id, operation_id),
    ).fetchone()
    if row:
        row["processed"] = int(row["processed"])
        row["total"] = int(row["total"])
    return row


@router.post("/{site_id}/wizard/confirm", status_code=202)
@operation_policy("resource_scoped", "spaces.administer")
def generate_spaces(site_id: int, payload: WizardInputs, connection: Database,
                    command_id: Annotated[UUID, Header(alias="Idempotency-Key")],
                    version: int = Depends(expected_version)):
    _can_read_operation(connection, site_id)
    inputs = payload.model_dump(mode="json")
    command = SpaceCommand(connection, command_id, "generate_spaces",
                           {**inputs, "site_id":site_id, "site_version":version})
    if command.previous is not None:
        # Older confirmations already created the complete hierarchy.
        if "created" in command.previous:
            total = command.previous["created"]
            return {"id":command_id, "state":"succeeded", "processed":total, "total":total}
        return wizard_status(site_id, connection, command_id)
    site, hierarchy = _setup(connection, site_id)
    review = _review(connection, site, hierarchy, payload, version)
    accepted = connection.execute(
        """INSERT INTO space_operations(id,site_id,requested_by,request_id,source,site_version,inputs,total)
           VALUES (%s,%s,current_user_id(),nullif(current_setting('app.request_id',true),'')::uuid,
                   current_setting('app.event_source'),%s,%s,%s)
           ON CONFLICT DO NOTHING RETURNING id""",
        (command_id, site_id, version, Jsonb(inputs), review["total"]),
    ).fetchone()
    if not accepted:
        raise HTTPException(409, detail="This confirmation belongs to another operation")
    command.finish({"site_id":site_id, "operation_id":str(command_id)})
    return wizard_status(site_id, connection, command_id)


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


def _levels_review(connection,site_id,payload,version, *, writing=False):
    if writing:
        _require_admin(connection, site_id, change_structure=True)
    hierarchy = connection.execute(
        """SELECT h.id,h.levels,h.version FROM space_hierarchies h JOIN spaces s ON s.hierarchy_id=h.id
           WHERE s.id=%s AND s.space_type='site' AND space_site_access(s.id,'spaces.administer')"""
        + (" FOR UPDATE OF h" if writing else ""), (site_id,),
    ).fetchone()
    if hierarchy is None:
        raise HTTPException(404,detail="Site not found")
    if hierarchy["version"]!=version:
        raise HTTPException(412,detail="The Site levels have changed")
    effects = connection.execute(
        """SELECT space_template_valid(%(levels)s) AS valid,
           count(*) FILTER (WHERE s.parent_id IS NOT NULL) AS descendants,
           count(*) FILTER (WHERE array_position(%(levels)s,s.space_type) IS NULL OR
             (s.parent_id IS NOT NULL AND parent.space_type IS DISTINCT FROM (%(levels)s::text[])[array_position(%(levels)s,s.space_type)-1])) AS incompatible,
           count(*) FILTER (WHERE cfg.box_usage='not_used' AND 'slot'=ANY(%(levels)s)) AS incompatible_sites,
           count(*) FILTER (WHERE s.space_type<>(%(levels)s::text[])[cardinality(%(levels)s::text[])] AND (
               EXISTS(SELECT FROM physical_boxes b WHERE b.current_space_id=s.id OR b.assigned_space_id=s.id)
               OR EXISTS(SELECT FROM aggregations a WHERE a.current_space_id=s.id OR a.assigned_space_id=s.id))) AS affected_storage
           FROM spaces s LEFT JOIN spaces parent ON parent.id=s.parent_id LEFT JOIN space_sites cfg ON cfg.id=s.id
           WHERE s.site_id=%(id)s""", {"levels":payload.levels,"id":site_id},
    ).fetchone()
    effects["can_save"] = bool(effects["valid"] and not effects["incompatible"]
                         and not effects["incompatible_sites"] and not effects["affected_storage"])
    return hierarchy,effects


@router.post("/{site_id}/hierarchy/preview")
@operation_policy("resource_scoped","spaces.administer")
def preview_hierarchy(site_id:int,payload:SiteLevels,connection:Database,version:int=Depends(expected_version)):
    return _levels_review(connection,site_id,payload,version)[1]


@router.put("/{site_id}/hierarchy")
@operation_policy("resource_scoped","spaces.administer")
def edit_hierarchy(site_id:int,payload:SiteLevels,connection:Database,version:int=Depends(expected_version)):
    hierarchy,effects = _levels_review(connection,site_id,payload,version,writing=True)
    if not effects["can_save"]:
        raise HTTPException(409,detail="The hierarchy change conflicts with existing spaces or Site settings")
    if hierarchy["levels"] != payload.levels:
        connection.execute("UPDATE space_hierarchies SET levels=%s WHERE id=%s",(payload.levels,hierarchy["id"]))
        if hierarchy["levels"][-1] != payload.levels[-1]:
            connection.execute("UPDATE space_sites SET terminal_limit=NULL WHERE id=%s AND terminal_limit IS NOT NULL", (site_id,))
            # An open Site form can still contain a limit for the previous level.
            connection.execute("UPDATE spaces SET version=version+1 WHERE id=%s", (site_id,))
    return _detail(connection,site_id)
