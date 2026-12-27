"""Put Code 128 images in the positions from the Word template."""

from io import BytesIO
import re
import secrets
import time

from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)
from reportlab.graphics.barcode.code128 import Code128
import zxingcpp


def pattern(value):
    """Keep the full number. Use manual entry for text outside Code 128."""
    if not value.isascii() or not value.isprintable():
        return None
    code = Code128(value)
    code.validate()
    code.encode()
    runs = code.decompose()
    return runs if sum(ord(c.lower()) - 96 for c in runs) + 24 <= 280 else None


def draw(runs):
    widths = [ord(char.lower()) - 96 for char in runs]
    # Leave a quiet zone of 12 modules on each side.
    modules = sum(widths) + 24
    image = Image.new("1", (modules * 5, 160), 1)
    pen = ImageDraw.Draw(image)
    x = 60
    for run, width in zip(runs, widths):
        end = x + width * 5
        if run.isupper():
            pen.rectangle((x, 0, end - 1, 159), fill=0)
        x = end
    return image


def barcode(value):
    runs = pattern(value)
    return draw(runs) if runs else None


def pdf_image(image, value):
    """Check the number before the image enters the PDF."""
    code = zxingcpp.read_barcode(
        image.convert("L"), formats=zxingcpp.BarcodeFormat.Code128
    )
    if code is None or code.text != value:
        raise ValueError("Incorrect picklist barcode")
    stream = DecodedStreamObject()
    stream.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(image.width),
            NameObject("/Height"): NumberObject(image.height),
            NameObject("/BitsPerComponent"): NumberObject(1),
            NameObject("/ColorSpace"): NameObject("/DeviceGray"),
        }
    )
    stream.set_data(image.tobytes())
    return stream.flate_encode()


def replace_positions(content, markers, next_name):
    """Keep the page commands intact when Writer uses plain image names."""
    data = content.get_data()
    # Writer normally encodes text as hex. Use the PDF parser for literal strings,
    # comments, inline images, escaped names or a different command format.
    if len(markers) == 1 and not any(
        token in data for token in (b"(", b"%", b"BI", b"#")
    ):
        name = next(iter(markers)).encode("ascii")
        if re.fullmatch(rb"/Im[0-9]+", name):
            command = re.compile(rb"(?m)^" + name + rb"(?= Do(?:\s|$))")
            if len(command.findall(data)) == data.count(name):
                content.set_data(
                    command.sub(lambda _: next_name().encode("ascii"), data)
                )
                return
    operations = content.operations
    for args, op in operations:
        if op == b"Do" and args[0] in markers:
            args[0] = next_name()
    content.operations = operations


class Barcodes:
    def __init__(self, marker=None, entries=None):
        # Keep the random marker and the ordered patterns private to one preview.
        self.pixels = (
            bytes.fromhex(marker) if marker else secrets.token_bytes(55 * 9 * 3)
        )
        self.entries = entries if entries is not None else []
        self.prepare_seconds = 0.0

    def picture(self):
        buf = BytesIO()
        Image.frombytes("RGB", (55, 9), self.pixels).save(buf, "PNG")
        buf.seek(0)
        return buf

    def prepare(self, number):
        start = time.monotonic()
        runs = pattern(number)
        if runs:
            self.entries.append((number, runs))
        self.prepare_seconds += time.monotonic() - start
        return bool(runs)

    def matches(self, page, name, checked):
        obj = page["/Resources"]["/XObject"][name]
        if obj.get("/Subtype") != "/Image" or (
            obj.get("/Width"),
            obj.get("/Height"),
        ) != (55, 9):
            return False
        # For plain Writer RGB images, avoid parsing all drawing commands on the page.
        # A resource name can refer to different images on different pages.
        ref = getattr(obj, "indirect_reference", None)
        key = (ref.idnum, ref.generation) if ref is not None else None
        if key is not None and key in checked:
            return checked[key]
        if (
            obj.get("/BitsPerComponent") == 8
            and obj.get("/ColorSpace") == "/DeviceRGB"
            and obj.get("/Filter") == "/FlateDecode"
            and not any(
                k in obj for k in ("/Decode", "/Mask", "/SMask", "/DecodeParms")
            )
        ):
            pixels = obj.get_data()
        else:
            pixels = page.images[name].image.convert("RGB").tobytes()
        match = pixels == self.pixels
        if key is not None:
            checked[key] = match
        return match

    def apply(self, data):
        """Replace each marker in print order. Keep the Word position and size."""
        if not self.entries:
            return data
        writer = PdfWriter(clone_from=PdfReader(BytesIO(data), strict=True))
        index = 0
        checked = {}
        for page in writer.pages:
            # Writer can share a resource dictionary across the complete document.
            resources = DictionaryObject(page["/Resources"])
            images = DictionaryObject(resources.get("/XObject", {}))
            markers = {key for key in images if self.matches(page, key, checked)}
            if not markers:
                continue
            content = page.get_contents()

            def next_name():
                nonlocal index
                if index >= len(self.entries):
                    raise ValueError("Extra barcode position")
                value, runs = self.entries[index]
                name = NameObject(f"/WathiqCode{index}")
                if name in images:
                    raise ValueError("Duplicate image name")
                images[name] = writer._add_object(pdf_image(draw(runs), value))
                index += 1
                return name

            replace_positions(content, markers, next_name)
            for marker in markers:
                del images[marker]
            resources[NameObject("/XObject")] = images
            page[NameObject("/Resources")] = resources
            page.replace_contents(content.flate_encode())
        if index != len(self.entries):
            raise ValueError("Missing barcode position")
        result = BytesIO()
        writer.write(result)
        return result.getvalue()
