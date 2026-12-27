"""Run in the temporary LibreOffice profile for the binding comparison only."""

import socket

import uno


def option(name, value):
    prop = uno.createUnoStruct("com.sun.star.beans.PropertyValue")
    prop.Name = name
    prop.Value = value
    return prop


def run(*args):
    # The comparison tool supplies the address in the private copy of this file.
    desktop = XSCRIPTCONTEXT.getDesktop()  # noqa: F821
    options = (
        option("Hidden", True),
        option("ReadOnly", True),
        option(
            "MacroExecutionMode",
            uno.getConstantByName("com.sun.star.document.MacroExecMode.NEVER_EXECUTE"),
        ),
        option(
            "UpdateDocMode",
            uno.getConstantByName("com.sun.star.document.UpdateDocMode.NO_UPDATE"),
        ),
    )
    settings = (
        option("UseLosslessCompression", True),
        option("ReduceImageResolution", False),
    )
    export = (
        option("FilterName", "writer_pdf_Export"),
        option("FilterData", uno.Any("[]com.sun.star.beans.PropertyValue", settings)),
    )
    with socket.socket(socket.AF_UNIX) as conn:
        conn.connect(PROBE_ADDRESS)  # noqa: F821
        conn.sendall(b"R")
        with conn.makefile("rb") as jobs:
            for line in jobs:
                source = line.decode("ascii").rstrip("\n")
                target = source.removesuffix(".docx") + ".pdf"
                doc = desktop.loadComponentFromURL(source, "_blank", 0, options)
                try:
                    doc.storeToURL(target, export)
                finally:
                    doc.close(True)
                conn.sendall(b"K")


g_exportedScripts = (run,)
