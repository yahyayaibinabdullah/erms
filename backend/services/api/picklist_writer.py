"""Run only in the Python script provider of a private LibreOffice profile."""

import socket
import threading

import uno
import unohelper
from com.sun.star.awt import XCallback


def option(name, value):
    prop = uno.createUnoStruct("com.sun.star.beans.PropertyValue")
    prop.Name = name
    prop.Value = value
    return prop


class Export(unohelper.Base, XCallback):
    """Run one PDF export on the Office event thread."""

    def __init__(self, desktop, source, target, preview_filter):
        self.desktop = desktop
        self.source = source
        self.target = target
        self.preview_filter = preview_filter
        self.done = threading.Event()
        self.status = b"E"

    def notify(self, data):
        try:
            self.convert()
            self.status = b"K"
        except Exception:
            # The supervisor retires this slot. Do not send document details.
            pass
        finally:
            self.done.set()

    def convert(self):
        options = (
            option("Hidden", True),
            option("ReadOnly", True),
            option(
                "MacroExecutionMode",
                uno.getConstantByName(
                    "com.sun.star.document.MacroExecMode.NEVER_EXECUTE"
                ),
            ),
            option(
                "UpdateDocMode",
                uno.getConstantByName("com.sun.star.document.UpdateDocMode.NO_UPDATE"),
            ),
        )
        if self.preview_filter:
            export = (option("FilterName", self.preview_filter),)
        else:
            # Only a picklist requires lossless barcode images.
            settings = (
                option("UseLosslessCompression", True),
                option("ReduceImageResolution", False),
            )
            export = (
                option("FilterName", "writer_pdf_Export"),
                option(
                    "FilterData",
                    uno.Any("[]com.sun.star.beans.PropertyValue", settings),
                ),
            )
        doc = self.desktop.loadComponentFromURL(self.source, "_blank", 0, options)
        if doc is None:
            raise RuntimeError("Cannot load the document")
        try:
            doc.storeToURL(self.target, export)
        finally:
            doc.close(True)


def serve(desktop, callback):
    # Keep the event thread available for normal command conversions.
    with socket.socket(socket.AF_UNIX) as conn:
        conn.connect(ADDRESS)  # noqa: F821
        conn.sendall(b"R")
        with conn.makefile("rb") as jobs:
            while True:
                mode = jobs.readline(16)
                if not mode:
                    return
                source = jobs.readline(32768)
                target = jobs.readline(32768)
                preview_filter = None
                if mode == b"preview\n":
                    suffix = (
                        "." + source[:-1].rpartition(b".")[2].decode("ascii").lower()
                    )
                    preview_filter = PREVIEW_FILTERS.get(suffix)  # noqa: F821
                if not (
                    source.startswith(b"file:///")
                    and source.endswith(b"\n")
                    and (
                        preview_filter
                        or (
                            mode == b"picklist\n"
                            and source.lower().endswith(b".docx\n")
                        )
                    )
                    and target.startswith(b"file:///")
                    and target.endswith(b".pdf\n")
                ):
                    conn.sendall(b"E")
                    return
                job = Export(
                    desktop,
                    source[:-1].decode("ascii"),
                    target[:-1].decode("ascii"),
                    preview_filter,
                )
                callback.addCallback(job, None)
                job.done.wait()
                conn.sendall(job.status)
                if job.status != b"K":
                    return


def run(*args):
    context = XSCRIPTCONTEXT.getComponentContext()  # noqa: F821
    callback = context.ServiceManager.createInstanceWithContext(
        "com.sun.star.awt.AsyncCallback", context
    )
    desktop = XSCRIPTCONTEXT.getDesktop()  # noqa: F821
    threading.Thread(target=serve, args=(desktop, callback), daemon=True).start()


g_exportedScripts = (run,)
