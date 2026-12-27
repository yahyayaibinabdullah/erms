"""Check the Word positions and the barcodes in the final PDF."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from docx import Document
from fastapi import HTTPException
from pypdf import PdfReader
import pytest
import zxingcpp

from .. import office_pool, physical_picklist as pick
from ..document_conversion import _libreoffice_binary
from ..picklist_barcodes import Barcodes, barcode, pdf_image


def filled(numbers, layout=None):
    template = (pick.DIRECTORY / "picklist.default.docx").read_bytes()
    if layout:
        buf = BytesIO()
        layout.save(buf)
        template = buf.getvalue()
    values = {field: "Test" for field in pick.HEADER}
    rows = [
        {**{field: "Test" for field in pick.ITEM}, "item.number": number}
        for number in numbers
    ]
    codes = Barcodes()
    return pick.fill(template, values, rows, 5_000_000, codes), codes


def test_manual_entry_and_duplicate_placeholders():
    data, codes = filled(["وحدة", "X" * 100])
    assert not codes.entries
    assert codes.apply(b"original") == b"original"
    assert (
        sum(
            "Manual entry" in cell.text
            for table in Document(BytesIO(data)).tables
            for row in table.rows
            for cell in row.cells
        )
        == 2
    )
    document = Document(pick.DIRECTORY / "picklist.default.docx")
    cell = next(
        c
        for table in document.tables
        for row in table.rows
        for c in row.cells
        if "item.barcode" in c.text
    )
    cell.add_paragraph("{{ item.barcode }}")
    with pytest.raises(HTTPException):
        filled(["PICK-001"], document)


def test_barcode_must_match_the_number():
    with pytest.raises(ValueError, match="Incorrect"):
        pdf_image(barcode("PICK-001"), "PICK-002")


@pytest.fixture
def office_root():
    # Use the short socket path of the service supervisor.
    with TemporaryDirectory(dir="/tmp") as directory:
        yield Path(directory)


def test_reuse_writer_with_changed_layout_and_manual_row(office_root):
    tmp_path = office_root
    resident = office_pool.Resident(tmp_path / "slot", _libreoffice_binary())
    document = Document(pick.DIRECTORY / "picklist.default.docx")
    document.add_paragraph("Local edition")
    numbers = ["PICK-001", "وحدة", "PICK-003", "PICK-004", "PICK-005", "PICK-006"]
    try:
        resident.start(time.monotonic() + 30)
        bridge = resident.writer
        channel = resident.channel
        expected = "pyuno" if channel else ("persistent" if bridge else "command")
        for n, layout in enumerate((None, document)):
            data, codes = filled(numbers, layout)
            source = tmp_path / f"private file {n}.docx"
            source.write_bytes(data)
            method = resident.export(
                source, tmp_path, time.monotonic() + 30, writer_pdf=True
            )
            assert resident.writer is bridge
            assert resident.channel is channel
            assert method == expected
            raw = source.with_suffix(".pdf").read_bytes()
            pdf = codes.apply(raw)
            assert pick.word.verify_pdf(pdf) == 2
            reader = PdfReader(BytesIO(pdf))
            text = " ".join(p.extract_text() for p in reader.pages)
            assert ("Local edition" in text) == bool(layout)
            assert "Manual entry" in text
            got = []
            for page in reader.pages:
                for args, op in page.get_contents().operations:
                    if op == b"Do" and args[0].startswith("/WathiqCode"):
                        image = page.images[args[0]].image
                        assert image.height == 160
                        got.append(zxingcpp.read_barcode(image.convert("L")).text)
            assert got == numbers[:1] + numbers[2:]
            other = Barcodes()
            other.prepare("PICK-999")
            with pytest.raises(ValueError, match="Missing"):
                other.apply(raw)
            codes.entries.pop()
            with pytest.raises(ValueError, match="Extra"):
                codes.apply(raw)
    finally:
        resident.stop()
    assert not (tmp_path / "slot").exists()
    if bridge:
        assert bridge.poll() is not None
    if channel:
        assert channel.fileno() == -1


@pytest.mark.parametrize("prefix", [b"q\n", b"% /Im51 Do\n(\x2fIm51 Do) Tj\n"])
def test_replace_only_real_image_calls(prefix):
    from pypdf.generic import ContentStream, DecodedStreamObject, NameObject
    from ..picklist_barcodes import replace_positions

    raw = DecodedStreamObject()
    raw.set_data(prefix + b"/Im51 Do Q\n/Im6 Do Q\n/Im51 Do Q\n")
    stream = ContentStream(raw, None)
    names = iter([NameObject("/One"), NameObject("/Two")])
    replace_positions(stream, {NameObject("/Im51")}, names.__next__)
    operations = stream.operations
    assert [args[0] for args, op in operations if op == b"Do"] == [
        "/One",
        "/Im6",
        "/Two",
    ]
    if prefix.startswith(b"%"):
        assert operations[0][0][0] == "/Im51 Do"


def test_fill_reuses_drawing_with_split_fields(monkeypatch):
    from docx.text.run import Run
    from docx.oxml.ns import qn

    doc = Document(pick.DIRECTORY / "picklist.default.docx")
    p = next(
        p
        for t in doc.tables
        for r in t.rows
        for c in r.cells
        for p in c.paragraphs
        if "item.number" in p.text
    )
    assert "item.number" in p.text
    before, after = p.text.split("item.number", 1)
    p.clear()
    p.add_run(before + "item.")
    p.add_run("number" + after + " · {{ item.number }}")
    original = Run.add_picture
    pictures = []

    def count(*args, **kwargs):
        pictures.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(Run, "add_picture", count)
    numbers = [f"PICK-{n:03d}" for n in range(1, 101)]
    numbers[22] = "وحدة"
    numbers[43] = "{{item.title}}"
    data, codes = filled(numbers, doc)
    assert len(pictures) == 1
    result = Document(BytesIO(data))
    ids = [d.get("id") for d in result._element.iter(qn("wp:docPr"))]
    assert len(ids) == len(set(ids)) >= 99
    assert [n for n, _ in codes.entries] == numbers[:22] + numbers[23:]
    text = pick.text_of(result._element)
    for n in numbers:
        assert text.count(n) == 2


def test_shared_marker_uses_exact_pixels_and_decodes_other_encodings():
    from types import SimpleNamespace
    from PIL import Image

    codes = Barcodes()
    checked = {}
    reads = []

    class ImageStream(dict):
        indirect_reference = SimpleNamespace(idnum=3, generation=0)

        def get_data(self):
            reads.append(1)
            return codes.pixels

    class Page(dict):
        images = {"/Im1": SimpleNamespace(image=Image.open(codes.picture()))}

    obj = ImageStream(
        {
            "/Subtype": "/Image",
            "/Width": 55,
            "/Height": 9,
            "/ColorSpace": "/DeviceRGB",
            "/Filter": "/FlateDecode",
            "/BitsPerComponent": 8,
        }
    )
    page = Page({"/Resources": {"/XObject": {"/Im1": obj}}})
    assert codes.matches(page, "/Im1", checked)
    assert codes.matches(page, "/Im1", checked)
    assert len(reads) == 1
    assert not Barcodes().matches(page, "/Im1", {})
    obj.indirect_reference = SimpleNamespace(idnum=4, generation=0)
    obj["/Filter"] = "/Other"
    assert codes.matches(page, "/Im1", checked)
    assert len(reads) == 2
