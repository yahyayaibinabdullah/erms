"""Fill one Arabic-first trip sheet. Repeat each address when the table crosses a page."""

from copy import deepcopy
from datetime import datetime, timezone
from itertools import groupby
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from docx import Document
from docx.shared import Mm
from docx.text.paragraph import Paragraph
from fastapi import HTTPException
from PIL import Image, ImageDraw
from reportlab.graphics.barcode.code128 import Code128

from .disposition import template_engine as word
from .physical_picklist import text_of
from .physical_scan_labels import TYPES

DIRECTORY = Path(__file__).resolve().parents[3] / "templates/physical-moves"


def snapshot(c, o, trip):
    n = o["trip_size"]
    lines = o["lines"][(trip - 1) * n : trip * n]
    if not lines or any(l["issue"] for l in lines) or all(l["state"] == "placed" for l in lines):
        raise HTTPException(409, detail={"message_key": "spaces.ui.mo_unavailable"})
    kinds = [l["kind"] for l in lines]
    keys = [l["id"] for l in lines]
    # Use the same lock keys and identifiers as the label printer.
    c.execute(
        """SELECT pg_advisory_xact_lock(hashtextextended(kind||'/'||id,93150))
        FROM unnest(%s::text[],%s::bigint[]) AS x(kind,id) ORDER BY kind,id""",
        (kinds, keys),
    )
    c.execute(
        """INSERT INTO physical_scan_labels(kind,entity_id,identifier)
        SELECT x.kind,x.id,coalesce(CASE WHEN x.kind='box' AND NOT EXISTS(
            SELECT FROM physical_scan_labels l WHERE l.kind=x.kind AND l.entity_id=x.id)
            THEN b.scan_id END,gen_random_uuid())
        FROM unnest(%s::text[],%s::bigint[]) AS x(kind,id)
        LEFT JOIN physical_boxes b ON x.kind='box' AND b.id=x.id
        WHERE NOT EXISTS(SELECT FROM physical_scan_labels l
             WHERE l.kind=x.kind AND l.entity_id=x.id AND retired_at IS NULL)
        ORDER BY x.kind,x.id""",
        (kinds, keys),
    )
    rows = c.execute(
        """SELECT kind,entity_id,identifier FROM physical_scan_labels
        JOIN unnest(%s::text[],%s::bigint[]) AS x(kind,entity_id) USING(kind,entity_id)
        WHERE retired_at IS NULL FOR SHARE OF physical_scan_labels""",
        (kinds, keys),
    ).fetchall()
    labels = {
        (r["kind"], r["entity_id"]): f"W1-{TYPES[r['kind']]}-{r['identifier'].hex.upper()}" for r in rows
    }
    return dict(order=f"MV-{o['id']:03d}", revision=str(o["revision"]), trip=str(trip), worker=o["worker"]), [
        dict(l, barcode=labels[l["kind"], l["id"]]) for l in lines
    ]


def barcode(payload):
    """Draw each Code 128 module at a whole number of pixels."""
    bars = Code128(payload)
    bars.validate()
    bars.encode()
    pattern = bars.decompose()
    widths = [ord(ch.lower()) - 96 for ch in pattern]
    image = Image.new("1", ((sum(widths) + 24) * 3, 112), 1)
    brush = ImageDraw.Draw(image)
    x = 36
    for ch, width in zip(pattern, widths):
        if ch.isupper():
            brush.rectangle((x, 0, x + 3 * width - 1, 111), fill=0)
        x += width * 3
    stream = BytesIO()
    image.save(stream, format="PNG")
    stream.seek(0)
    return stream


def fill(content, data, zone, limit):
    word.parts(content, limit)
    doc = Document(BytesIO(content))
    fields, lines = data
    values = dict(
        fields,
        zone=zone,
        printed=datetime.now(timezone.utc).astimezone(ZoneInfo(zone)).strftime("%Y-%m-%d %H:%M"),
    )
    if len(doc.tables) != 2:
        word.invalid()
    tables = []
    for table, step in zip(doc.tables, ("pick", "place")):
        root = table._tbl
        parent = root.getparent()
        anchor = root.getnext()
        if anchor is None or len(table.rows) != 3:
            word.invalid()
        parent.remove(root)
        tables.append((root, parent, anchor, step))
    seen = set()
    for part in doc.part.package.parts:
        if part is doc.part or part.partname.startswith(("/word/header", "/word/footer")):
            for p in word.paragraphs(part.element):
                seen.update(word.TOKEN.findall(text_of(p)))
                word._replace(p, values)
    if seen != set(values):
        word.invalid()
    for table, parent, anchor, step in tables:
        pick = step == "pick"
        ordered = lines if pick else sorted(lines, key=lambda l: (l["target_path"], l["code"], l["id"]))

        def stop(line):
            address = line["origin" if pick else "address"]
            return (
                address.rsplit("/", 1)[0]
                if address and line.get("source_level" if pick else "level") == "slot"
                else address
            )

        for address, group in groupby(ordered, key=stop):
            root = deepcopy(table)
            anchor.addprevious(root)
            sample = root.tr_lst[-1]
            root.remove(sample)
            header = step + ".address"
            if set(word.TOKEN.findall(text_of(root))) != {header}:
                word.invalid()
            for p in word.paragraphs(root):
                word._replace(p, {header: address or "بانتظار الوضع / Awaiting placement"})
            for line in group:
                note = " · ".join(
                    m["code"] + " @ " + (m["origin"] or "—") for m in line["members"] if m["pack"]
                )
                location = line["origin" if pick else "address"]
                slot = location.rsplit("/", 1)[-1] + "   /   " if location != address else ""
                values = {
                    "item.code": slot + line["code"],
                    "item.barcode": "",
                    "item.note": note,
                    "item.other": line["address" if pick else "origin"] or "—",
                    "item.check": (
                        "[x]"
                        if line["state"] == "placed" or (pick and line["state"] == "transit")
                        else "[    ]"
                    ),
                }
                row = deepcopy(sample)
                root.append(row)
                tokens = word.TOKEN.findall(text_of(row))
                if set(tokens) != set(values) or tokens.count("item.barcode") != 1:
                    word.invalid()
                for p in word.paragraphs(row):
                    draw = "item.barcode" in word.TOKEN.findall(text_of(p))
                    word._replace(p, values)
                    if draw:
                        Paragraph(p, doc).add_run().add_picture(
                            barcode(line["barcode"]), width=Mm(71), height=Mm(9)
                        )
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


def render(data, settings, zone):
    path = DIRECTORY / "move.custom.docx"
    if not path.exists():
        path = DIRECTORY / "move.default.docx"
    limit = settings["MAX_RENDITION_SIZE_BYTES"]
    try:
        with path.open("rb") as f:
            filled = fill(f.read(limit + 1), data, zone, limit)
    except (HTTPException, ValueError, KeyError, OSError, ZoneInfoNotFoundError) as exc:
        raise HTTPException(422, detail={"code": "req_pick_template"}) from exc
    return word.render_filled(filled, settings, use_pool=True)[0]
