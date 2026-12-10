"""Export and import complete Site definitions."""

import hashlib
from collections import defaultdict
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, Header, Query, Response, UploadFile
from psycopg import Connection
from psycopg.types.json import Jsonb

from .authorization_policy import require_global_privilege
from .continuity_lock import acquire_continuity_shared_lock
from .database import get_consistent_connection
from .operation_policy import operation_policy
from .physical_spaces import _require_admin, creating_profile, insert_site
from .site_transfer_format import (
    Choices,
    FileModel,
    MAX_BYTES,
    MAX_SPACES,
    Package,
    Tree,
    decode,
    digest,
    encode,
    fail,
)
from .space_commands import SpaceCommand

router = APIRouter(prefix="/api/v1/physical-spaces", tags=["physical spaces"])
Session = Annotated[Connection, Depends(get_consistent_connection, scope="function")]
Admin = Depends(require_global_privilege("spaces.administer"))
H_FIELDS = "code,name,levels,translations,deactivated,deactivation_reason"


class ExportChoices(FileModel):
    include_security: bool
    include_contact: bool


def evidence(c, site, operation, operation_id, data):
    c.execute(
        """INSERT INTO event_history(entity_type,entity_id,operation,actor_type,actor_user_id,
            source,request_id,correlation_id,after_state,metadata)
        SELECT 'space',s.id,%s,coalesce(nullif(current_setting('app.actor_type',true),''),'user'),current_user_id(),
            coalesce(nullif(current_setting('app.event_source',true),''),'api'),nullif(current_setting('app.request_id',true),'')::uuid,
            %s,jsonb_build_object('site_id',s.site_id,'security_level_id',s.security_level_id,
            'full_address',space_full_address(s.id)),%s FROM spaces s WHERE s.id=%s""",
        (operation, operation_id, Jsonb({"file_version": 1, **data}), site),
    )


@router.post("/sites/{site_id}/export")
@operation_policy("resource_scoped", "spaces.administer")
def export_site(site_id: int, options: ExportChoices, connection: Session):
    c = connection
    _require_admin(c, site_id)
    h = c.execute(
        f"SELECT {H_FIELDS} FROM space_hierarchies WHERE id=(SELECT hierarchy_id FROM spaces WHERE id=%s)",
        (site_id,),
    ).fetchone()
    settings = c.execute(
        """SELECT st.address,st.telephone,st.box_usage,st.box_limit,st.terminal_limit,st.loan_days,
        st.reminder_days_before,st.overdue_reminder_days,st.escalation_days,CASE WHEN %s THEN u.email END AS contact_email
        FROM space_sites st JOIN users u ON u.id=st.contact_user_id WHERE st.id=%s""",
        (options.include_contact, site_id),
    ).fetchone()
    if options.include_contact and not settings["contact_email"]:
        fail("no_email")
    children = defaultdict(list)
    # Read batches so an oversized Site does not fill memory before the size check.
    minimum_bytes = 0
    with c.cursor(name="site_export") as cursor:
        cursor.itersize = 128
        cursor.execute(
            """SELECT s.id,s.parent_id,s.space_type AS type,s.code,s.name,s.description,s.translations,
        s.storage_order,s.deactivated,s.deactivation_reason,CASE WHEN %s THEN l.code END AS security_code,
        CASE WHEN %s THEN l.level_number END AS rank FROM spaces s JOIN security_levels l ON l.id=s.security_level_id
        WHERE s.site_id=%s AND s.id>0 ORDER BY s.storage_order,s.code,s.id LIMIT %s""",
            (
                options.include_security,
                options.include_security,
                site_id,
                MAX_SPACES + 1,
            ),
        )
        for count, row in enumerate(cursor, start=1):
            minimum_bytes += sum(
                len(v.encode("utf-8")) for v in row.values() if isinstance(v, str)
            )
            if row["translations"]:
                minimum_bytes += len(encode(row["translations"]))
            if count > MAX_SPACES or minimum_bytes > MAX_BYTES:
                fail("limit", 413)
            children[row["parent_id"]].append(row)
    nodes = []
    levels = {}

    def visit(row, parent):
        identity = row["id"]
        ref = "n" + str(len(nodes) + 1)
        node = {k: v for k, v in row.items() if k not in ("id", "parent_id", "rank")}
        nodes.append(dict(ref=ref, parent=parent, **node))
        if row["security_code"] is not None:
            levels[row["security_code"]] = row["rank"]
        for child in children[identity]:
            visit(child, ref)

    visit(children[None][0], None)
    data = encode(
        dict(
            format="wathiq.site",
            version=1,
            hierarchy=dict(ref="h", **h),
            site="n1",
            settings=settings,
            security_levels=levels,
            spaces=nodes,
        )
    )
    if len(data) > MAX_BYTES:
        fail("limit", 413)
    evidence(c, site_id, "SITE_DEFINITION_EXPORTED", uuid4(), options.model_dump())
    return Response(
        data,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="site-{site_id}.json"'},
    )


def read_input(file, options):
    def read_part(part):
        if isinstance(part, str):
            raw = part.encode("utf-8")
        else:
            if part.size is not None and part.size > MAX_BYTES:
                fail("limit", 413)
            raw = part.file.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            fail("limit", 413)
        return raw

    raw = read_part(file)
    return Tree(decode(raw, Package), hashlib.sha256(raw).hexdigest()), decode(
        read_part(options), Choices
    )


def matches(c, table, column, keys, replacements):
    # The caller supplies the table and column from the two registered reference types.
    level = ",d.level_number" if table == "security_levels" else ""
    fields = f"d.id,d.name,d.{column} AS code,d.version{level}"
    automatic = defaultdict(list)
    if keys:
        for row in c.execute(
            f"""SELECT k.source,{fields} FROM unnest(%s::text[]) k(source)
                JOIN {table} d ON lower(d.{column})=lower(k.source) ORDER BY d.id""",
            (list(keys),),
        ):
            automatic[row.pop("source")].append(row)
    manual = {}
    if replacements:
        manual = {
            r["id"]: r
            for r in c.execute(
                f"SELECT {fields} FROM {table} d WHERE d.id=ANY(%s)",
                (list(replacements),),
            )
        }
    return automatic, manual


def resolve(source, automatic, selected, manual):
    found = automatic.get(source, [])
    status = (
        "blank"
        if source is None
        else "missing" if not found else "matched" if len(found) == 1 else "ambiguous"
    )
    target = found[0] if status == "matched" else manual.get(selected)
    return dict(source=source, status=status, target=target)


def preview(c, tree, choices, offset, limit):
    p = tree.package
    h = p.hierarchy
    hierarchy = h.model_dump(exclude={"ref"})
    hierarchy["code"] = choices.hierarchy_code or h.code
    site_code = choices.site_code or tree.root.code
    if not hierarchy["code"].strip() or not site_code.strip():
        fail("invalid")
    existing = c.execute(
        f"SELECT id,version,{H_FIELDS} FROM space_hierarchies WHERE lower(code)=lower(%s)",
        (hierarchy["code"],),
    ).fetchone()
    issues = []
    if existing and any(existing[k] != v for k, v in hierarchy.items()):
        issues.append(dict(code="hierarchy_conflict", ref=hierarchy["code"]))
    if (
        existing
        and c.execute(
            "SELECT 1 FROM spaces WHERE hierarchy_id=%s AND space_type='site' AND lower(code)=lower(%s)",
            (existing["id"], site_code),
        ).fetchone()
    ):
        issues.append(dict(code="site_conflict", ref=site_code))
    if hierarchy["code"] != h.code or site_code != tree.root.code:
        # Preserve the file codes unless the destination has a conflict.
        original = c.execute(
            f"SELECT id,{H_FIELDS} FROM space_hierarchies WHERE lower(code)=lower(%s)",
            (h.code,),
        ).fetchone()
        original_site = (
            original
            and c.execute(
                "SELECT 1 FROM spaces WHERE hierarchy_id=%s AND space_type='site' AND lower(code)=lower(%s)",
                (original["id"], tree.root.code),
            ).fetchone()
        )
        if hierarchy["code"] != h.code and not (
            original_site
            or original
            and any(original[k] != v for k, v in h.model_dump(exclude={"ref"}).items())
        ):
            issues.append(dict(code="preserve_code", ref=h.code))
        if (
            site_code != tree.root.code
            and not original_site
            and not (
                existing
                and c.execute(
                    "SELECT 1 FROM spaces WHERE hierarchy_id=%s AND space_type='site' AND lower(code)=lower(%s)",
                    (existing["id"], tree.root.code),
                ).fetchone()
            )
        ):
            issues.append(dict(code="preserve_code", ref=tree.root.code))
    locales = (
        {
            r["language_tag"]
            for r in c.execute(
                "SELECT language_tag FROM supported_languages WHERE is_enabled AND language_tag=ANY(%s)",
                (list(tree.languages),),
            )
        }
        if tree.languages
        else set()
    )
    issues.extend(
        dict(code="language", ref=key) for key in sorted(tree.languages - locales)
    )
    if set(choices.security) - set(p.security_levels) or any(
        k not in tree.nodes or tree.nodes[k].security_code is not None
        for k in choices.blank_overrides
    ):
        fail("invalid_references")
    selected = set(choices.security.values()) | set(choices.blank_overrides.values())
    if choices.blank_security_id:
        selected.add(choices.blank_security_id)
    automatic, manual = matches(
        c, "security_levels", "code", p.security_levels, selected
    )
    mappings = {
        code: resolve(code, automatic, choices.security.get(code), manual)
        for code in sorted(p.security_levels)
    }
    if None in tree.by_security:
        mappings[None] = resolve(None, {}, choices.blank_security_id, manual)
    email = p.settings.contact_email
    users, chosen = matches(
        c,
        "users",
        "email",
        [email] if email else [],
        [choices.contact_id] if choices.contact_id else [],
    )
    contact = resolve(email, users, choices.contact_id, chosen)
    if not contact["target"]:
        issues.append(dict(code="contact_required", ref=email))
    resolved = {}
    for n in tree.ordered:
        resolved[n.ref] = (
            manual.get(choices.blank_overrides[n.ref])
            if n.ref in choices.blank_overrides
            else mappings[n.security_code]["target"]
        )
    missing = sum(v is None for v in resolved.values())
    if missing:
        issues.append(dict(code="security_required", count=missing))
    for n in tree.ordered:
        dest = resolved[n.ref]
        parent = resolved.get(n.parent)
        if dest and parent and dest["level_number"] > parent["level_number"]:
            issues.append(dict(code="ceiling", ref=n.ref))
            break
    ranks = [
        mappings[k]["target"]["level_number"]
        for k in sorted(p.security_levels, key=p.security_levels.get)
        if mappings[k]["target"]
    ]
    if any(a >= b for a, b in zip(ranks, ranks[1:])):
        issues.append(dict(code="rank"))
    # Bind the review to the complete file, replacements, and current destination identities and versions.
    signature = dict(
        file=tree.file_hash,
        choices=choices.model_dump(),
        hierarchy=existing,
        contact=contact,
        mappings=list(mappings.values()),
        manual=sorted(manual.values(), key=lambda r: r["id"]),
        languages=sorted(locales),
        issues=issues,
    )
    page = []
    for n in tree.ordered[offset : offset + limit]:
        parts = []
        ancestor = n
        while ancestor.parent:
            parts.append(ancestor.code)
            ancestor = tree.nodes[ancestor.parent]
        address = "/".join([hierarchy["code"], site_code, *reversed(parts)])
        page.append(
            dict(
                ref=n.ref,
                parent=n.parent,
                type=n.type,
                address=address,
                name=n.name,
                security=resolved[n.ref],
                source_security=n.security_code,
                deactivated=n.deactivated,
            )
        )
    mapping_rows = list(mappings.values())
    view = dict(
        token=digest(signature),
        ready=not issues,
        issues=issues,
        site_name=tree.root.name,
        site_code=site_code,
        hierarchy=hierarchy,
        hierarchy_exists=bool(existing),
        total=len(tree.nodes),
        counts=tree.counts,
        settings=p.settings.model_dump(),
        contact=contact,
        security=mapping_rows[offset : offset + limit],
        security_count=len(mapping_rows),
        spaces=page,
    )
    return view, existing, resolved


@router.post("/imports/preview", dependencies=[Admin])
@operation_policy(
    "relationship_scoped",
    conditional_resource_authorization={
        "creating_role_id": "Require an effective Site creation role"
    },
)
def preview_import(
    connection: Session,
    file: UploadFile = File(),
    options: str | UploadFile = Form(),
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
):
    tree, choices = read_input(file, options)
    creating_profile(connection, choices.creating_role_id)
    return preview(connection, tree, choices, offset, limit)[0]


@router.post("/imports/confirm", status_code=201, dependencies=[Admin])
@operation_policy(
    "relationship_scoped",
    conditional_resource_authorization={
        "creating_role_id": "Require an effective Site creation role"
    },
)
def confirm_import(
    connection: Session,
    command_id: Annotated[UUID, Header(alias="Idempotency-Key")],
    file: UploadFile = File(),
    options: str | UploadFile = Form(),
    token: str = Form(min_length=64, max_length=64),
):
    c = connection
    tree, choices = read_input(file, options)
    acquire_continuity_shared_lock(c)
    profile = creating_profile(c, choices.creating_role_id)
    p = tree.package
    cmd = SpaceCommand(
        c,
        command_id,
        "site_import",
        dict(file=tree.file_hash, choices=choices.model_dump(), token=token),
    )
    if cmd.previous:
        _require_admin(c, cmd.previous["site_id"])
        return cmd.previous
    view, existing, resolved = preview(c, tree, choices, 0, 1)
    if not view["ready"] or token != view["token"]:
        fail("changed", 409)
    hierarchy = view["hierarchy"]
    if existing:
        hierarchy_id = existing["id"]
    else:
        hierarchy_id = c.execute(
            """INSERT INTO space_hierarchies(code,name,levels,deactivated,deactivation_reason,translations)
            VALUES(%(code)s,%(name)s,%(levels)s,%(deactivated)s,%(deactivation_reason)s,%(translations)s) RETURNING id""",
            {
                **hierarchy,
                "translations": (
                    Jsonb(hierarchy["translations"])
                    if hierarchy["translations"] is not None
                    else None
                ),
            },
        ).fetchone()["id"]
    root = tree.root
    root_fields = root.model_dump(
        exclude={"ref", "parent", "type", "security_code", "translations", "code"}
    )
    settings = p.settings.model_dump(exclude={"contact_email"})
    payload = dict(
        **root_fields,
        **settings,
        code=view["site_code"],
        hierarchy_id=hierarchy_id,
        creating_role_id=choices.creating_role_id,
        contact_user_id=view["contact"]["target"]["id"],
        security_level_id=resolved[root.ref]["id"],
    )
    site_id = insert_site(c, payload, hierarchy_id, profile, root.translations)
    ids = {root.ref: site_id}
    for kind in hierarchy["levels"][1:]:
        inputs = []
        local = {}
        for n in tree.by_type[kind]:
            parent = ids[n.parent]
            inputs.append(
                dict(
                    parent=parent,
                    security=resolved[n.ref]["id"],
                    **n.model_dump(exclude={"ref", "parent", "type", "security_code"}),
                )
            )
            local[parent, n.code] = n.ref
        if inputs:
            created = c.execute(
                """INSERT INTO spaces(hierarchy_id,parent_id,space_type,code,name,description,
                    storage_order,security_level_id,deactivated,deactivation_reason,translations)
                SELECT %s,i.parent,%s,i.code,i.name,i.description,i.storage_order,i.security,i.deactivated,i.deactivation_reason,i.translations
                FROM jsonb_to_recordset(%s) i(parent bigint,code text,name text,description text,storage_order integer,
                    security bigint,deactivated boolean,deactivation_reason text,translations jsonb)
                ORDER BY i.parent,i.storage_order,i.code RETURNING id,parent_id,code""",
                (hierarchy_id, kind, Jsonb(inputs)),
            )
            for row in created:
                ids[local[row["parent_id"], row["code"]]] = row["id"]
    evidence(
        c,
        site_id,
        "SITE_DEFINITION_IMPORTED",
        command_id,
        dict(
            hierarchy={p.hierarchy.ref: hierarchy_id},
            spaces=ids,
            file_sha256=tree.file_hash,
            contact={
                "source": p.settings.contact_email,
                "id": view["contact"]["target"]["id"],
                "status": view["contact"]["status"],
            },
            security={
                n.security_code: resolved[n.ref]["id"]
                for n in tree.ordered
                if n.security_code is not None
            },
            blank_default=choices.blank_security_id,
            blank_overrides=choices.blank_overrides,
        ),
    )
    result = dict(
        site_id=site_id, hierarchy_id=hierarchy_id, total=len(ids), publication="draft"
    )
    cmd.finish(result)
    return result
