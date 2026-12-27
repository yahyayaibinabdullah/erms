"""Fill the Arabic-first Word picklist with the authorized physical units."""

from copy import deepcopy
from datetime import datetime, timezone
from io import BytesIO
import time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from docx import Document
from docx.shared import Mm
from docx.text.paragraph import Paragraph
from docx.text.run import Run
from docx.oxml.ns import qn
from fastapi import HTTPException

from .disposition import template_engine as word
from . import picklist_pool
from .office_pool import remaining

DIRECTORY = Path(__file__).resolve().parents[3] / "templates/physical-requests"
HEADER = {"request", "count", "site", "worker", "recipient", "printed", "zone"}
ITEM = {
    "item." + key
    for key in ("barcode", "number", "address", "box", "title", "stop", "window")
}


def text_of(node):
    return "".join(t.text or "" for t in node.findall(".//w:t", word.NS))


def row_replacements(row):
    """Locate the text fragments once. A field can span several formatted runs."""
    indices = {node: n for n, node in enumerate(row.iter(word.W + "t"))}
    for paragraph in word.paragraphs(row):
        matches = list(word.TOKEN.finditer(text_of(paragraph)))
        offset = 0
        for node in paragraph.iter(word.W + "t"):
            limit = offset + len(node.text or "")
            # Work from the end so a replacement cannot change a later offset.
            for field in reversed(matches):
                start, end = field.span()
                if offset < end and limit > start:
                    yield (
                        indices[node],
                        max(start - offset, 0),
                        min(end, limit) - offset,
                        field.group(1) if start >= offset else None,
                    )
            offset = limit


def fill(template, values, items, maximum, barcodes):
    """Repeat the row with the barcode. Word can split a placeholder across runs."""
    word.parts(template, maximum)
    document = Document(BytesIO(template))
    root = document._element
    rows = [
        row
        for row in root.findall(".//w:tr", word.NS)
        if "item.barcode" in word.TOKEN.findall(text_of(row))
    ]
    if len(rows) != 1:
        word.invalid()
    row = rows[0]
    parent, index = row.getparent(), row.getparent().index(row)
    parent.remove(row)
    keys = set()
    for paragraph in word.paragraphs(row):
        text = text_of(paragraph)
        keys.update(word.TOKEN.findall(text))
        residue = word.TOKEN.sub("", text)
        if "{{" in residue or "}}" in residue:
            word.invalid()
    if keys != ITEM or word.TOKEN.findall(text_of(row)).count("item.barcode") != 1:
        word.invalid()
    # Replace fixed fields before inserting user text. Never parse a filled value.
    found = set()
    for part in document.part.package.parts:
        if part is document.part or part.partname.startswith(
            ("/word/header", "/word/footer")
        ):
            for p in word.paragraphs(part.element):
                text = text_of(p)
                found.update(word.TOKEN.findall(text))
                residue = word.TOKEN.sub("", text)
                if "{{" in residue or "}}" in residue:
                    word.invalid()
                word._replace(p, values)
    if found != HEADER:
        word.invalid()
    # Build the drawing once. Word requires a unique identifier for every copy.
    placeholder = next(
        p
        for p in word.paragraphs(row)
        if "item.barcode" in word.TOKEN.findall(text_of(p))
    )
    if not word.TOKEN.fullmatch(text_of(placeholder).strip()):
        word.invalid()
    paragraph = Paragraph(placeholder, document)
    paragraph.clear()
    shape = paragraph.add_run().add_picture(
        barcodes.picture(), width=Mm(55), height=Mm(9)
    )
    drawing = shape._inline.docPr
    drawing_tag = qn("wp:docPr")
    marker_index = list(row.iter(drawing_tag)).index(drawing)
    next_id = int(drawing.get("id"))
    replacements = list(row_replacements(row))
    for offset, item in enumerate(items):
        clone = deepcopy(row)
        nodes = list(clone.iter(word.W + "t"))
        for node_index, start, end, key in replacements:
            node = nodes[node_index]
            text = node.text or ""
            node.text = text[:start] + (item[key] if key else "") + text[end:]
            node.set(qn("xml:space"), "preserve")
        supported = barcodes.prepare(item["item.number"])
        for slot, prop in enumerate(list(clone.iter(drawing_tag))):
            if slot == marker_index and not supported:
                run = next(prop.iterancestors(word.W + "r"))
                Run(run, paragraph).text = "إدخال يدوي / Manual entry"
            else:
                prop.set("id", str(next_id))
                next_id += 1
        parent.insert(index + offset, clone)
    buf = BytesIO()
    document.save(buf)
    return buf.getvalue()


def snapshot(rows, worker, zone_name):
    try:
        zone = ZoneInfo(zone_name)
    except (ValueError, ZoneInfoNotFoundError):
        word.invalid("request_invalid_dates")

    def distinct(key):
        return " / ".join(dict.fromkeys(r[key] for r in rows))

    def moment(value):
        return value.astimezone(zone).strftime("%Y-%m-%d %H:%M")

    values = dict(
        request=str(rows[0]["request_id"]),
        count=str(len(rows)),
        worker=worker,
        site=distinct("site_name"),
        recipient=distinct("recipient"),
        zone=zone.key,
    )
    items = []
    for r in rows:
        number = r["unit_code"] or r["aggregation_number"]
        title = r["title"]
        if number != r["aggregation_number"]:
            title += "  ·  " + r["aggregation_number"]
        items.append(
            {
                "item.stop": str(r["pick_stop"]),
                "item.address": r["pick_address"] or "—",
                "item.box": r["pick_box"] or "—",
                "item.title": title,
                "item.number": number,
                "item.window": moment(r["starts_at"]) + " – " + moment(r["ends_at"]),
            }
        )
    return values, items


def render(snapshot_data, settings):
    values, items = snapshot_data
    limit = settings["MAX_RENDITION_SIZE_BYTES"]
    path = DIRECTORY / "picklist.custom.docx"
    if not path.exists():
        path = DIRECTORY / "picklist.default.docx"
    printed = datetime.now(timezone.utc).astimezone(ZoneInfo(values["zone"]))
    deadline = time.monotonic() + settings["DOCUMENT_CONVERSION_TIMEOUT_SECONDS"]
    try:
        with path.open("rb") as source:
            template = source.read(limit + 1)
    except OSError as exc:
        raise HTTPException(422, detail={"code": "req_pick_template"}) from exc
    fields = dict(
        values=dict(values, printed=printed.strftime("%Y-%m-%d %H:%M")),
        items=items,
        limit=limit,
    )
    try:
        filled, plan, metrics = picklist_pool.run("prepare", template, fields, deadline)
    except (RuntimeError, OSError, ValueError) as exc:
        raise HTTPException(503, detail={"code": "req_pick_convert"}) from exc
    if metrics.get("invalid_template"):
        raise HTTPException(422, detail={"code": "req_pick_template"})

    def finish(data):
        return picklist_pool.run("finish", data, plan, deadline)[0]

    try:
        limits = dict(
            MAX_RENDITION_SIZE_BYTES=limit,
            DOCUMENT_CONVERSION_TIMEOUT_SECONDS=remaining(deadline),
        )
        return word.render_filled(filled, limits, use_pool=True, finish=finish)[0]
    except (HTTPException, RuntimeError, OSError, ValueError) as exc:
        raise HTTPException(503, detail={"code": "req_pick_convert"}) from exc
