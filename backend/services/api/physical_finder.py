"""Find visible storage spaces and boxes from a name, code, address, or label."""
from typing import Annotated

from fastapi import APIRouter, Query, Request
from pydantic import Field

from .entity_localization import localized_projection, preferred_language
from .operation_policy import operation_policy
from .physical_scan_labels import resolve, unavailable
from .physical_spaces import Database, READABLE_BOX_SCOPE, READABLE_STORAGE


router = APIRouter(prefix="/api/v1/physical-spaces", tags=["physical spaces"])

# Build each visible address once. Codes can repeat under different parents.
_SEARCH = READABLE_STORAGE + """, paths(id,address) AS (
    SELECT s.id,s.code FROM readable r JOIN spaces s ON s.id=r.site_id
    UNION ALL
    SELECT child.id,p.address||'/'||child.code FROM paths p JOIN spaces child ON child.parent_id=p.id
), candidates AS (
    SELECT 'space' AS kind,s.id,s.space_type,s.code,s.name,s.translations,p.address,s.parent_id AS context_id,
           NULL::text AS external_reference
    FROM paths p JOIN spaces s USING(id)
    UNION ALL
    SELECT 'box',b.id,'box',b.code,b.code,NULL,p.address,b.current_space_id,b.external_reference
    FROM physical_boxes b LEFT JOIN paths p ON p.id=b.current_space_id
    """ + READABLE_BOX_SCOPE + """ AND NOT %(spaces_only)s
), matches AS (
    SELECT c.*, CASE
        WHEN (kind='box' AND lower(code)=lower(%(q)s)) OR
             (kind='space' AND strpos(%(q)s,'/')>0 AND lower(address)=lower(%(q)s)) THEN 0
        WHEN lower(code)=lower(%(q)s) OR lower(name)=lower(%(q)s) THEN 1
        WHEN lower(external_reference)=lower(%(q)s) THEN 2 ELSE 3 END AS priority
    FROM candidates c
    WHERE code ILIKE %(pattern)s OR name ILIKE %(pattern)s OR address ILIKE %(pattern)s
       OR external_reference ILIKE %(pattern)s OR EXISTS (
           SELECT FROM jsonb_each(translations) tr WHERE tr.value->>'name' ILIKE %(pattern)s)
), page AS (
    SELECT * FROM matches
    ORDER BY priority,lower(code),address,kind,id LIMIT %(limit)s OFFSET %(offset)s
)
SELECT page.*,counts.total,p.name AS context_name,p.translations AS context_translations,
       CASE WHEN %(spaces_only)s THEN (
           SELECT page.space_type=h.levels[cardinality(h.levels)] FROM spaces node
           JOIN space_hierarchies h ON h.id=node.hierarchy_id WHERE node.id=page.id
       ) END AS is_terminal
FROM (SELECT count(*) AS total FROM matches) counts LEFT JOIN page ON true
LEFT JOIN spaces p ON p.id=page.context_id
ORDER BY priority,lower(page.code),page.address,kind,page.id"""


def _scan(connection, value, *, spaces_only):
    label = resolve(connection, value.upper())
    if label["kind"] == "space":
        query = """SELECT 'space' AS kind,s.id,s.space_type,s.code,s.name,s.translations,
            space_full_address(s.id) AS address,p.name AS context_name,p.translations AS context_translations,
            s.space_type=h.levels[cardinality(h.levels)] AS is_terminal
            FROM spaces s JOIN readable r ON r.site_id=s.site_id JOIN space_hierarchies h ON h.id=s.hierarchy_id
            LEFT JOIN spaces p ON p.id=s.parent_id
            WHERE s.id=%s"""
    elif label["kind"] == "box" and not spaces_only:
        query = """SELECT 'box' AS kind,b.id,'box' AS space_type,b.code,b.code AS name,NULL AS translations,
            space_full_address(b.current_space_id) AS address,curr.name AS context_name,
            curr.translations AS context_translations FROM physical_boxes b """ + READABLE_BOX_SCOPE + " AND b.id=%s"
    else:
        unavailable()
    row = connection.execute(READABLE_STORAGE + query, (label["id"],)).fetchone()
    if not row:
        unavailable()
    return row


@router.get("/find")
@operation_policy("relationship_scoped")
def find_storage(connection: Database, request: Request, q: str = Query(min_length=1),
                 limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
                 spaces_only: bool = False):
    term = q.strip()
    if not term:
        return {"items": [], "total": 0, "has_more": False, "direct": None}
    if term.upper().startswith("W1-"):
        match = _scan(connection, term, spaces_only=spaces_only)
        rows = [] if offset else [match]
        direct = {"kind": match["kind"], "id": match["id"]}
        total = 1
    else:
        literal = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        rows = connection.execute(_SEARCH, {"q": term, "pattern": "%" + literal + "%",
                                            "limit": limit, "offset": offset, "spaces_only": spaces_only}).fetchall()
        total = rows[0]["total"]
        if rows[0]["id"] is None:
            rows = []
        direct = None
        if not offset and rows and rows[0]["priority"] == 0:
            direct = {"kind": rows[0]["kind"], "id": rows[0]["id"]}
    language = preferred_language(connection, request)
    items = []
    for row in rows:
        parent = {"name": row["context_name"], "translations": row["context_translations"]}
        items.append({"id": row["id"], "kind": row["kind"], "space_type": row["space_type"],
                      "code": row["code"], "address": row["address"],
                      "name": localized_projection(row, language, "name")["name"],
                      "context_name": localized_projection(parent, language, "name")["name"]})
        if spaces_only:
            items[-1]["is_terminal"] = row["is_terminal"]
    return {"items": items, "total": total, "has_more": offset + len(items) < total, "direct": direct}


@router.get("/addresses")
@operation_policy("relationship_scoped")
def selected_addresses(
    connection: Database,
    space_id: list[Annotated[int, Field(gt=0, le=2**63 - 1)]] = Query(min_length=1, max_length=100),
):
    """Resolve one condition without disclosing spaces outside the caller's Sites."""
    rows = connection.execute(READABLE_STORAGE + """
        SELECT s.id, space_full_address(s.id) AS address
        FROM spaces s JOIN readable r ON r.site_id=s.site_id
        WHERE s.id=ANY(%s::bigint[]) ORDER BY s.id""", (space_id,)).fetchall()
    return {"items": rows}
