"""Export and import complete Site definitions."""

import hashlib
from collections import defaultdict
from tempfile import SpooledTemporaryFile
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import StreamingResponse
from psycopg import Connection
from psycopg.types.json import Jsonb

from .application_settings import cache as settings_cache
from .authorization_policy import require_global_privilege
from .continuity_lock import acquire_continuity_shared_lock
from .database import get_consistent_connection
from .entity_localization import (
    localized_projection,
    preferred_language,
    preferred_language_for_user,
)
from .operation_policy import operation_policy
from .physical_spaces import (
    _ALLOWED_ROOTS,
    _check_wizard_idle,
    _require_admin,
    creating_profile,
    insert_site,
)
from .site_transfer_format import (
    Choices,
    FileModel,
    Package,
    Tree,
    decode,
    digest,
    encode,
    fail,
)
from .space_commands import SpaceCommand
from .space_setup import refresh_space_statistics

router = APIRouter(prefix="/api/v1/physical-spaces", tags=["physical spaces"])
Session = Annotated[Connection, Depends(get_consistent_connection, scope="function")]
Admin = Depends(require_global_privilege("spaces.administer"))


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
        (operation, operation_id, Jsonb({"file_version": 2, **data}), site),
    )


BATCH_SIZE = 1000
CHUNK_SIZE = 1024 * 1024


def _limit(c):
    return settings_cache.for_connection(c)["MAX_UPLOAD_SIZE_BYTES"]


def _file_response(file, site_id):
    def stream():
        with file:
            while part := file.read(CHUNK_SIZE):
                yield part

    file.seek(0)
    return StreamingResponse(
        stream(),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="site-{site_id}.json"',
            "Cache-Control": "private, no-store",
        },
    )


def _queue(c, key, kind, inputs, site_id=None, upload=None):
    command = SpaceCommand(
        c, key, "background_site_" + kind, dict(site_id=site_id, **inputs)
    )
    if not command.previous:
        if not c.execute(
            """INSERT INTO space_operations(id,kind,site_id,requested_by,request_id,source,inputs)
               VALUES (%s,%s,%s,current_user_id(),nullif(current_setting('app.request_id',true),'')::uuid,
                       current_setting('app.event_source'),%s)
               ON CONFLICT DO NOTHING RETURNING id""",
            (key, kind, site_id, Jsonb(inputs)),
        ).fetchone():
            fail("changed", 409)
        if upload:
            for i, part in enumerate(iter(lambda: upload.read(CHUNK_SIZE), b"")):
                _save_part(c, key, i, part)
        command.finish({"operation_id": str(key)})
    return _status(c, key, 0, 1)["items"][0]


def _save_part(c, key, i, part):
    c.execute(
        "INSERT INTO space_transfer_chunks(operation_id,part,content) VALUES (%s,%s,%s)",
        (key, i, part),
    )


def _status(c, key, offset, limit):
    rows = c.execute(
        _ALLOWED_ROOTS + """, page AS MATERIALIZED (
               SELECT w.id,w.kind,w.state,w.site_id,w.error_code,w.requested_at,w.finished_at,w.download_expires_at,
                      w.processed,w.total,w.requested_by
               FROM space_operations w LEFT JOIN allowed_sites a ON a.site_id=w.site_id
               WHERE w.requested_by=current_user_id() AND w.kind IN ('export','import')
                 AND (%s::uuid IS NULL OR w.id=%s) AND (w.site_id IS NULL OR a.admin)
               ORDER BY w.requested_at DESC,w.id DESC LIMIT %s OFFSET %s
           )
           SELECT w.id,w.kind,w.state,w.site_id,s.code,s.name,s.translations,w.error_code,
                  w.requested_at,w.finished_at,w.download_expires_at,w.requested_by,coalesce(p.processed,w.processed) AS processed,
                  coalesce(p.total,w.total) AS total,
                  w.kind='export' AND w.state='succeeded' AND w.download_expires_at>statement_timestamp() AND EXISTS (
                      SELECT FROM space_transfer_chunks WHERE operation_id=w.id AND part=0) AS downloadable
           FROM page w LEFT JOIN spaces s ON s.id=w.site_id
           LEFT JOIN space_transfer_progress p ON p.operation_id=w.id AND w.state='running'
           ORDER BY w.requested_at DESC,w.id DESC""",
        (key, key, limit + 1, offset),
    ).fetchall()
    if key and not rows:
        fail("unavailable", 404)
    language = preferred_language_for_user(c, rows[0]["requested_by"]) if rows else None
    for row in rows:
        row["name"] = localized_projection(row, language, "name")["name"]
        del row["translations"], row["requested_by"]
        row.update(processed=int(row["processed"]), total=int(row["total"]))
    return dict(items=rows[:limit], more=len(rows) > limit, max_bytes=_limit(c))


@router.get("/transfers", dependencies=[Admin])
@operation_policy("resource_scoped", "spaces.administer")
def transfers(
    connection: Session,
    operation_id: UUID | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
):
    return _status(connection, operation_id, offset, limit)


@router.get("/transfers/{operation_id}/file", dependencies=[Admin])
@operation_policy("resource_scoped", "spaces.administer")
def download_export(
    operation_id: UUID,
    connection: Annotated[
        Connection, Depends(get_consistent_connection, scope="request")
    ],
):
    row = _status(connection, operation_id, 0, 1)["items"][0]
    if not row["downloadable"]:
        fail("unavailable", 404)

    def stream():
        for part in _parts(connection, operation_id):
            yield part

    return StreamingResponse(
        stream(),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="site-{row["site_id"]}.json"',
            "Cache-Control": "private, no-store",
        },
    )


def _parts(c, key):
    with c.cursor(name="site_parts") as cursor:
        cursor.itersize = 1
        cursor.execute(
            "SELECT content FROM space_transfer_chunks WHERE operation_id=%s ORDER BY part",
            (key,),
        )
        for row in cursor:
            yield row["content"]


@router.post("/sites/{site_id}/export")
@operation_policy("resource_scoped", "spaces.administer")
def export_site(
    site_id: int,
    options: ExportChoices,
    connection: Session,
    response: Response,
    prefer: str = Header(""),
    command_id: UUID | None = Header(None, alias="Idempotency-Key"),
):
    _check_wizard_idle(connection, site_id)
    _require_admin(connection, site_id)
    if prefer == "respond-async":
        response.status_code = 202
        return _queue(
            connection, command_id or uuid4(), "export", options.model_dump(), site_id
        )
    # Keep the direct API response for existing clients. Release the transaction before download.
    file = SpooledTemporaryFile(max_size=CHUNK_SIZE)
    try:
        for part in export_parts(connection, site_id, options, uuid4()):
            file.write(part)
        return _file_response(file, site_id)
    except BaseException:
        file.close()
        raise


def export_parts(c, site_id, options, operation_id, progress=None):
    h = c.execute(
        "SELECT levels FROM space_hierarchies WHERE id=(SELECT hierarchy_id FROM spaces WHERE id=%s)",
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
    header = dict(
        format="wathiq.site",
        version=2,
        levels=h["levels"],
        site="n1",
        settings=settings,
    )
    yield encode(header)[:-1] + b',"spaces":['
    levels = {}
    count = 0
    total = c.execute(
        "SELECT count(*) AS n FROM spaces WHERE site_id=%s AND id>0", (site_id,)
    ).fetchone()["n"]
    if progress:
        progress(0, total)
    # Assign file references in the database. Use a stable order within each level.
    with c.cursor(name="site_export") as cursor:
        cursor.execute(
            """WITH refs AS MATERIALIZED (
                    SELECT id,parent_id,row_number() OVER (
                        ORDER BY array_position(%s::text[],space_type::text),parent_id,storage_order,code,id) AS n
                    FROM spaces WHERE site_id=%s AND id>0
               )
               SELECT 'n'||r.n AS ref,'n'||p.n AS parent,s.space_type AS type,s.code,s.name,s.description,
                      s.translations,s.storage_order,s.deactivated,s.deactivation_reason,
                      CASE WHEN %s THEN l.code END AS security_code,l.level_number AS rank
               FROM refs r LEFT JOIN refs p ON p.id=r.parent_id JOIN spaces s ON s.id=r.id
               JOIN security_levels l ON l.id=s.security_level_id ORDER BY r.n""",
            (h["levels"], site_id, options.include_security),
        )
        while rows := cursor.fetchmany(BATCH_SIZE):
            for row in rows:
                rank = row.pop("rank")
                if row["security_code"] is not None:
                    levels[row["security_code"]] = rank
            yield (b"," if count else b"") + encode(rows)[1:-1]
            count += len(rows)
            if progress:
                progress(count, total)
    if not count or count != total:
        fail("changed", 409)
    yield b'],"security_levels":' + encode(levels) + b"}"
    evidence(c, site_id, "SITE_DEFINITION_EXPORTED", operation_id, options.model_dump())


def _upload(file, options, c):
    maximum = _limit(c)

    def check(part):
        if part.size is not None and part.size > maximum:
            fail("limit", 413)
        digest = hashlib.sha256()
        size = 0
        part.file.seek(0)
        while data := part.file.read(CHUNK_SIZE):
            size += len(data)
            if size > maximum:
                fail("limit", 413)
            digest.update(data)
        part.file.seek(0)
        return digest.hexdigest()

    if isinstance(options, str):
        raw = options.encode("utf-8")
        if len(raw) > maximum:
            fail("limit", 413)
    else:
        check(options)
        raw = options.file.read()
    choices = decode(raw, Choices)
    creating_profile(c, choices.creating_role_id)
    return check(file), choices


def read_input(file, options, c):
    checksum, choices = _upload(file, options, c)
    return Tree(decode(file.file.read(), Package), checksum), choices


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


def preview(c, tree, choices, offset, limit, language=None):
    p = tree.package
    site_code = choices.site_code or tree.root.code
    if not site_code.strip():
        fail("invalid")
    codes = c.execute(
        """SELECT lower(code)=lower(%s) AS destination,lower(code)=lower(%s) AS source
           FROM spaces WHERE space_type='site' AND lower(code) IN (lower(%s),lower(%s))""",
        (site_code, tree.root.code, site_code, tree.root.code),
    ).fetchall()
    issues = []
    if any(r["destination"] for r in codes):
        issues.append(dict(code="site_conflict", ref=site_code))
    if site_code != tree.root.code and not any(r["source"] for r in codes):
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
        contact=contact,
        mappings=list(mappings.values()),
        manual=sorted(manual.values(), key=lambda r: r["id"]),
        languages=sorted(locales),
        issues=issues,
    )

    def display_name(node):
        if language is None:
            return node.name
        return localized_projection(
            {"name": node.name, "translations": node.translations}, language, "name"
        )["name"]

    page = []
    for n in tree.ordered[offset : offset + limit]:
        parts = []
        ancestor = n
        while ancestor.parent:
            parts.append(ancestor.code)
            ancestor = tree.nodes[ancestor.parent]
        address = "/".join([site_code, *reversed(parts)])
        page.append(
            dict(
                ref=n.ref,
                parent=n.parent,
                type=n.type,
                address=address,
                name=display_name(n),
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
        site_name=display_name(tree.root),
        site_code=site_code,
        levels=p.levels,
        total=len(tree.nodes),
        counts=tree.counts,
        settings=p.settings.model_dump(),
        contact=contact,
        security=mapping_rows[offset : offset + limit],
        security_count=len(mapping_rows),
        spaces=page,
    )
    return view, resolved


@router.post("/imports/preview", dependencies=[Admin])
@operation_policy(
    "relationship_scoped",
    conditional_resource_authorization={
        "creating_role_id": "Require an effective Site creation role"
    },
)
def preview_import(
    connection: Session,
    request: Request,
    file: UploadFile = File(),
    options: str | UploadFile = Form(),
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
):
    tree, choices = read_input(file, options, connection)
    return preview(
        connection,
        tree,
        choices,
        offset,
        limit,
        preferred_language(connection, request),
    )[0]


@router.post("/imports/confirm", status_code=201, dependencies=[Admin])
@operation_policy(
    "relationship_scoped",
    conditional_resource_authorization={
        "creating_role_id": "Require an effective Site creation role"
    },
)
def confirm_import(
    connection: Session,
    response: Response,
    command_id: Annotated[UUID, Header(alias="Idempotency-Key")],
    file: UploadFile = File(),
    options: str | UploadFile = Form(),
    token: str = Form(min_length=64, max_length=64),
    prefer: str = Header(""),
):
    c = connection
    checksum, choices = _upload(file, options, c)
    inputs = dict(file=checksum, choices=choices.model_dump(), token=token)
    if prefer == "respond-async":
        response.status_code = 202
        return _queue(c, command_id, "import", inputs, upload=file.file)
    cmd = SpaceCommand(c, command_id, "site_import", inputs)
    if cmd.previous:
        _require_admin(c, cmd.previous["site_id"])
        return cmd.previous
    tree = Tree(decode(file.file.read(), Package), checksum)
    result = apply_import(c, tree, choices, token, command_id)
    cmd.finish(result)
    return result


def apply_import(c, tree, choices, token, command_id, progress=None):
    acquire_continuity_shared_lock(c)
    profile = creating_profile(c, choices.creating_role_id)
    p = tree.package
    view, resolved = preview(c, tree, choices, 0, 1)
    if not view["ready"] or token != view["token"]:
        fail("changed", 409)
    hierarchy_id = c.execute(
        "INSERT INTO space_hierarchies(levels) VALUES (%s) RETURNING id", (p.levels,)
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
    for kind in p.levels[1:]:
        nodes = tree.by_type[kind]
        for i in range(0, len(nodes), BATCH_SIZE):
            inputs = []
            local = {}
            for n in nodes[i : i + BATCH_SIZE]:
                parent = ids[n.parent]
                inputs.append(
                    dict(
                        parent=parent,
                        security=resolved[n.ref]["id"],
                        **n.model_dump(
                            exclude={"ref", "parent", "type", "security_code"}
                        ),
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
            if progress:
                progress(len(ids), len(tree.nodes))
    if len(ids) != len(tree.nodes):
        fail("changed", 409)
    refresh_space_statistics(c, len(ids))
    evidence(
        c,
        site_id,
        "SITE_DEFINITION_IMPORTED",
        command_id,
        dict(
            file_version=p._source_version,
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
    result = dict(site_id=site_id, total=len(ids), publication="draft")
    return result


def run_transfer(c, work, progress):
    key, inputs = work["id"], work["inputs"]
    if work["kind"] == "export":
        site = work["site_id"]
        _check_wizard_idle(c, site)
        _require_admin(c, site)
        options = ExportChoices.model_validate(inputs)
        for i, part in enumerate(export_parts(c, site, options, key, progress)):
            _save_part(c, key, i, part)
        return site
    choices = Choices.model_validate(inputs["choices"])
    creating_profile(c, choices.creating_role_id)
    maximum = _limit(c)
    raw = bytearray()
    for part in _parts(c, key):
        if len(raw) + len(part) > maximum:
            fail("limit", 413)
        raw.extend(part)
    if hashlib.sha256(raw).hexdigest() != inputs["file"]:
        fail("changed", 409)
    tree = Tree(decode(raw, Package), inputs["file"])
    del raw
    progress(0, len(tree.nodes))
    result = apply_import(c, tree, choices, inputs["token"], key, progress)
    progress(result["total"], result["total"])
    return result["site_id"]
