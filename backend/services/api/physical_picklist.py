"""Fill the Arabic-first Word picklist with the authorized physical units."""

from copy import deepcopy
from datetime import datetime, timezone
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

DIRECTORY = Path(__file__).resolve().parents[3] / "templates/physical-requests"
HEADER = {"request", "count", "site", "worker", "recipient", "printed", "zone"}
ITEM = {
    "item." + key
    for key in ("barcode", "number", "address", "box", "title", "stop", "window")
}


def barcode(value):
    """Keep the full number. Use manual entry for text outside Code 128."""
    if not value.isascii() or not value.isprintable():
        return None
    code = Code128(value)
    code.validate()
    code.encode()
    runs = code.decompose()
    widths = [ord(char.lower()) - 96 for char in runs]
    # Leave a quiet zone of 12 modules on each side.
    modules = sum(widths) + 24
    if modules > 280:
        return None
    image = Image.new("1", (modules * 5, 160), 1)
    pen = ImageDraw.Draw(image)
    x = 60
    for run, width in zip(runs, widths):
        end = x + width * 5
        if run.isupper():
            pen.rectangle((x, 0, end - 1, 159), fill=0)
        x = end
    buf = BytesIO()
    image.save(buf, "PNG")
    buf.seek(0)
    return buf


def text_of(node):
    return "".join(t.text or "" for t in node.findall(".//w:t", word.NS))


def fill(template, values, items, maximum):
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
    if keys != ITEM:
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
    for offset, item in enumerate(items):
        clone = deepcopy(row)
        parent.insert(index + offset, clone)
        for p in word.paragraphs(clone):
            text = text_of(p)
            if "item.barcode" in word.TOKEN.findall(text):
                if (
                    not word.TOKEN.fullmatch(text.strip())
                    or text.strip().count("{{") != 1
                ):
                    word.invalid()
                paragraph = Paragraph(p, document)
                paragraph.clear()
                image = barcode(item["item.number"])
                if image:
                    paragraph.add_run().add_picture(image, width=Mm(55), height=Mm(9))
                else:
                    paragraph.add_run("إدخال يدوي / Manual entry")
            else:
                word._replace(p, item)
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
    try:
        with path.open("rb") as source:
            filled = fill(
                source.read(limit + 1),
                dict(values, printed=printed.strftime("%Y-%m-%d %H:%M")),
                items,
                limit,
            )
    except (
        HTTPException,
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ) as exc:
        raise HTTPException(422, detail={"code": "req_pick_template"}) from exc
    try:
        return word.render_filled(filled, settings)[0]
    except HTTPException as exc:
        raise HTTPException(503, detail={"code": "req_pick_convert"}) from exc
