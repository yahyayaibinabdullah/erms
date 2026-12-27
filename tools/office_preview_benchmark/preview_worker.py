"""Append these timers only to the script in the disposable Impress test profile."""

import json
import time


class TimedDocument:
    def __init__(self, doc, timings):
        self.doc = doc
        self.timings = timings

    def storeToURL(self, *args):
        return measure(self.timings, "export", self.doc.storeToURL, *args)

    def close(self, *args):
        return measure(self.timings, "close", self.doc.close, *args)


class TimedDesktop:
    def __init__(self, desktop, timings):
        self.desktop = desktop
        self.timings = timings

    def loadComponentFromURL(self, *args):
        doc = measure(self.timings, "load", self.desktop.loadComponentFromURL, *args)
        if doc is None:
            return None
        return TimedDocument(doc, self.timings)


def measure(timings, name, function, *args):
    start = time.perf_counter()
    cpu = time.process_time()
    value = function(*args)
    timings[name + "_ms"] = round((time.perf_counter() - start) * 1000, 2)
    timings[name + "_cpu_ms"] = round((time.process_time() - cpu) * 1000, 2)
    return value


convert_document = Export.convert  # noqa: F821


def profile_conversion(self):
    if self.preview_filter != "impress_pdf_Export":
        return convert_document(self)
    timings = {}
    self.desktop = TimedDesktop(self.desktop, timings)
    convert_document(self)
    with open(TIMING_FILE, "a", encoding="ascii") as stream:  # noqa: F821
        stream.write(json.dumps(timings) + "\n")


Export.convert = profile_conversion  # noqa: F821
