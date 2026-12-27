"""Time Impress import, PDF export and close on the synthetic slide deck."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
import re
from shutil import copyfile
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import ZipFile

from pypdf import PdfReader

from backend.services.api import document_conversion, office_pool


class TimedResident(office_pool.Resident):
    def launch(self, deadline, *extra):
        if self.limit:
            # This test sets the LibreOffice option only on its own child process.
            self.env["MAX_CONCURRENCY"] = str(self.limit)
        self.timings = self.root / "timings.jsonl"
        script = self.root / "profile/user/Scripts/python/Picklist.py"
        timers = Path(__file__).with_name("preview_worker.py").read_text()
        with script.open("a", encoding="utf-8") as writer:
            writer.write(f"\nTIMING_FILE = {str(self.timings)!r}\n" + timers)
        super().launch(deadline, *extra)

    def start_fallback(self, deadline):
        raise RuntimeError("Impress measurements require embedded PyUNO")


def without_tables(source, control):
    # Keep the same slide count, titles, master and format in the test copy.
    removed = 0
    with ZipFile(source) as src, ZipFile(control, "w") as out:
        for entry in src.infolist():
            data = src.read(entry)
            if re.fullmatch(r"ppt/slides/slide[0-9]+\.xml", entry.filename):
                data, count = re.subn(
                    rb"<p:graphicFrame>.*?</p:graphicFrame>", b"", data, flags=re.S
                )
                assert count == 1
                removed += count
            out.writestr(entry, data)
    assert removed == 60


def fingerprint(pdf):
    with pdf.open("rb") as stream:
        pages = PdfReader(stream, strict=True).pages
        assert len(pages) == 60
        digest = sha256()
        for number, page in enumerate(pages, 1):
            assert f"site {number}" in page.extract_text()
            digest.update(page.get_contents().get_data())
        return digest.hexdigest()


def run(deck, rounds):
    binary = document_conversion._libreoffice_binary()
    with TemporaryDirectory(dir="/tmp") as folder:
        root = Path(folder)
        original = root / "tables.pptx"
        control = root / "titles.pptx"
        copyfile(deck, original)
        without_tables(original, control)
        fingerprints = {}
        slots = []
        try:
            for limit in (0, 2):
                slot = TimedResident(root / str(limit), binary)
                slot.limit = limit
                slots.append(slot)
                slot.start(monotonic() + 30)
            for repeat in range(rounds + 1):
                order = slots if repeat % 2 else reversed(slots)
                for slot in order:
                    for source in (original, control):
                        out = root / f"{repeat}-{slot.limit}-{source.stem}"
                        out.mkdir()
                        start = monotonic()
                        method = slot.export(source, out, start + 90)
                        total = round(1000 * (monotonic() - start), 2)
                        assert method == "pyuno"
                        timings = json.loads(slot.timings.read_text().splitlines()[-1])
                        signature = fingerprint(out / source.with_suffix(".pdf").name)
                        assert (
                            fingerprints.setdefault(source.stem, signature) == signature
                        )
                        print(
                            json.dumps(
                                dict(
                                    host=platform.system(),
                                    repeat=repeat,
                                    limit=slot.limit,
                                    deck=source.stem,
                                    total_ms=total,
                                    content_sha256=signature,
                                    **timings,
                                )
                            ),
                            flush=True,
                        )
        finally:
            for slot in slots:
                slot.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("deck", type=Path)
    parser.add_argument("--rounds", type=int, default=4)
    args = parser.parse_args()
    run(args.deck, args.rounds)
