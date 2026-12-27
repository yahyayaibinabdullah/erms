"""Launcher-owned headless LibreOffice pool, shared over a private Unix socket."""

from contextlib import ExitStack, contextmanager
import json
import logging
import multiprocessing
from multiprocessing.connection import wait
import os
from pathlib import Path
import secrets
import select
import signal
import shutil
import socket
import subprocess
import tempfile
import threading
import time

from backend.services.processing_workspace import working_copy_fds

log = logging.getLogger(__name__)
# Private launcher-to-child IPC address, never sourced as deployment configuration.
_ENDPOINT = "_WATHIQ_OFFICE_POOL_SOCKET"
# Keep the original barcode pixels. Resampling also delays long picklists.
_WRITER_PDF = "pdf:writer_pdf_Export:" + json.dumps(
    {
        "UseLosslessCompression": {"type": "boolean", "value": "true"},
        "ReduceImageResolution": {"type": "boolean", "value": "false"},
    },
    separators=(",", ":"),
)
_ANCHOR = (
    '<office:document xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
    'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
    'office:mimetype="application/vnd.oasis.opendocument.text" office:version="1.3">'
    "<office:body><office:text><text:p>Wathiq</text:p></office:text></office:body></office:document>"
)

PROFILE_SETTINGS = """<oor:items xmlns:oor="http://openoffice.org/2001/registry">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting">
  <prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>
<item oor:path="/org.openoffice.Office.Writer/Content/Update">
  <prop oor:name="Link" oor:op="fuse"><value>2</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/History">
  <prop oor:name="PickListSize" oor:op="fuse"><value>0</value></prop></item>
<item oor:path="/org.openoffice.Office.Recovery/AutoSave">
  <prop oor:name="Enabled" oor:op="fuse"><value>false</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Save/Document">
  <prop oor:name="CreateBackup" oor:op="fuse"><value>false</value></prop></item>
</oor:items>"""


def endpoint():
    return os.environ.get(_ENDPOINT)


def remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError("document conversion timed out")
    return seconds


def request_export(address, source, output, timeout, *, writer_pdf=False):
    """Pass the processing-copy locks with the request, including across API worker death."""
    submitted = time.monotonic()
    deadline = submitted + timeout
    payload = json.dumps([str(source), str(output), deadline, writer_pdf]).encode()
    queued = exported = 0.0
    for attempt in range(2):
        submitted = time.monotonic()
        with socket.socket(socket.AF_UNIX) as conn:
            conn.setblocking(False)
            while True:
                try:
                    conn.connect(address)
                    break
                except (BlockingIOError, ConnectionRefusedError):
                    time.sleep(min(0.05, remaining(deadline)))
            conn.settimeout(remaining(deadline))
            socket.send_fds(conn, [b"J"], list(working_copy_fds()))
            conn.sendall(payload)
            conn.shutdown(socket.SHUT_WR)
            with conn.makefile("rb") as reader:
                reply = reader.readline(4096)
        if reply.startswith((b"OK ", b"WORKER_EXITED ")):
            status, started, finished, method = reply.decode("ascii").split()
            queued += float(started) - submitted
            exported += float(finished) - float(started)
            if status == "OK":
                return dict(
                    queue=round(queued * 1000, 2),
                    export=round(exported * 1000, 2),
                    method=method,
                    retries=attempt,
                )
            if attempt == 0:
                remaining(deadline)
                continue
            raise RuntimeError("LibreOffice worker exited twice")
        raise RuntimeError(
            reply.decode(errors="replace").strip() or "LibreOffice worker disconnected"
        )


class WorkerExited(RuntimeError):
    pass


def writer_command(binary):
    """Use the Java interface from the same installation as the converter."""
    java = shutil.which("java")
    if not java:
        return None
    program = Path(shutil.which(binary) or binary).resolve().parent
    for jar, native in (
        (
            program.parent / "Resources/java/libreoffice.jar",
            program.parent / "Frameworks",
        ),
        (program / "classes/libreoffice.jar", program),
    ):
        if jar.is_file():
            return [
                java,
                "-Xmx64m",
                "-Djava.awt.headless=true",
                "-Djava.library.path=" + str(native),
                "-cp",
                str(jar),
                str(Path(__file__).with_name("PicklistWriter.java")),
            ]
    return None


class Resident:
    # Ordinary documents use the default PDF options for each application.
    preview_filters = {
        ".docx": "writer_pdf_Export",
        ".xlsx": "calc_pdf_Export",
        ".pptx": "impress_pdf_Export",
    }

    def __init__(self, root, binary):
        self.root = root
        self.binary = binary
        self.writer = None
        self.channel = None
        self.process = None
        self.profile = "-env:UserInstallation=" + (root / "profile").as_uri()

    def stop_writer(self):
        if self.channel is not None:
            self.channel.close()
            self.channel = None
        if self.writer is not None:
            with self.writer:
                self.writer.kill()
            self.writer = None

    def signal_group(self, sig):
        try:
            os.killpg(self.process.pid, sig)
        except ProcessLookupError:
            return
        except PermissionError as error:
            # On macOS the socket can close before the process exit is visible.
            # Ignore the signal error only after the owned process has exited.
            try:
                self.process.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                raise error from None

    def stop(self):
        self.stop_writer()
        if self.process is not None:
            if self.process.poll() is None:
                self.signal_group(signal.SIGTERM)
                try:
                    self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.signal_group(signal.SIGKILL)
                    self.process.wait()
            self.process = None
        if self.root.exists():
            shutil.rmtree(self.root)

    def start(self, deadline):
        self.prepare()
        stage = "connection"
        try:
            limit = min(deadline, time.monotonic() + 10)
            self.start_embedded(limit)
            stage = "picklist export"
            method = self.probe(limit)
            # A blocked Office event thread would prevent normal viewer conversions.
            stage = "embedded viewer export"
            viewer = self.root / "viewer.docx"
            shutil.copyfile(self.root / "ready.docx", viewer)
            if self.export(viewer, self.root, limit) != "pyuno" or not (
                viewer.with_suffix(".pdf").read_bytes().startswith(b"%PDF-")
            ):
                raise RuntimeError("Invalid embedded preview PDF")
            stage = "command export"
            text = self.root / "command.txt"
            text.write_text("Wathiq")
            self.forward(text, self.root, limit, False)
            if not text.with_suffix(".pdf").read_bytes().startswith(b"%PDF-"):
                raise RuntimeError("Invalid viewer readiness PDF")
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            log.warning(
                "Embedded PyUNO unavailable for slot %s during %s (%s). Try Java UNO.",
                self.root.name,
                stage,
                type(exc).__name__,
            )
            self.prepare()
            self.start_fallback(deadline)
            method = self.probe(deadline)
        log.info(
            "LibreOffice slot %s ready (PID %s, %s)",
            self.root.name,
            self.process.pid,
            method,
        )

    def prepare(self):
        self.stop()
        self.root.mkdir(mode=0o700)
        user = self.root / "profile" / "user"
        user.mkdir(parents=True, mode=0o700)
        (user / "registrymodifications.xcu").write_text(PROFILE_SETTINGS)
        # Install Changa only in this private profile. Keep the system fonts available.
        fonts = user / "fonts"
        fonts.mkdir()
        shutil.copyfile(
            Path(__file__).parent / "messaging/pdf_assets/disposition/Changa.ttf",
            fonts / "Changa.ttf",
        )
        anchor = self.root / "resident.fodt"
        anchor.write_text(_ANCHOR)
        self.options = [
            self.binary,
            "--headless",
            "--nologo",
            "--nodefault",
            "--norestore",
            self.profile,
        ]
        # Do not pass the API Python paths or service credentials to Office.
        self.env = {
            key: value
            for key, value in os.environ.items()
            if key
            in (
                "HOME",
                "USER",
                "LANG",
                "LOGNAME",
                "PATH",
                "TZ",
                "JAVA_HOME",
                "FONTCONFIG_FILE",
                "FONTCONFIG_PATH",
                "XDG_CACHE_HOME",
                "XDG_DATA_HOME",
                "XDG_DATA_DIRS",
                "XDG_CONFIG_HOME",
            )
            or key.startswith("LC_")
        }
        # Keep the API virtual environment out of Office's Python search path.
        self.env["PATH"] = os.pathsep.join(
            entry
            for entry in os.get_exec_path()
            if os.path.isabs(entry)
            and not (Path(entry).parent / "pyvenv.cfg").is_file()
        )
        self.env.update(
            SAL_DISABLE_OPENCL="1",
            TMPDIR=str(self.root),
            PYTHONDONTWRITEBYTECODE="1",
            PYTHONPYCACHEPREFIX=str(self.root / "cache"),
        )

    def launch(self, deadline, *extra):
        self.process = subprocess.Popen(
            [
                *self.options,
                "--pidfile=" + str(self.root / "pid"),
                *extra,
                str(self.root / "resident.fodt"),
            ],
            env=self.env,
            start_new_session=True,
            umask=0o077,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        while not (self.root / ".~lock.resident.fodt#").exists():
            if self.process.poll() is not None:
                raise RuntimeError("LibreOffice worker failed to start")
            time.sleep(min(0.05, remaining(deadline)))

    def start_embedded(self, deadline):
        scripts = self.root / "profile/user/Scripts/python"
        scripts.mkdir(parents=True)
        address = str(self.root / "writer")
        script = (
            Path(__file__).with_name("picklist_writer.py").read_text(encoding="utf-8")
        )
        (scripts / "Picklist.py").write_text(
            script
            + f"\nADDRESS = {address!r}\nPREVIEW_FILTERS = {self.preview_filters!r}\n",
            encoding="utf-8",
        )
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(address)
            listener.listen(1)
            self.launch(
                deadline,
                "vnd.sun.star.script:Picklist.py$run?language=Python&location=user",
            )
            while self.process.poll() is None:
                listener.settimeout(min(0.2, remaining(deadline)))
                try:
                    self.channel, _ = listener.accept()
                    break
                except socket.timeout:
                    continue
            else:
                raise WorkerExited("LibreOffice exited before the PyUNO connection")
        self.wait_writer(b"R", deadline)

    def start_fallback(self, deadline):
        command = writer_command(self.binary)
        pipe = secrets.token_hex(16)
        listener = (
            [f"--accept=pipe,name={pipe};urp;StarOffice.ComponentContext"]
            if command
            else []
        )
        self.launch(deadline, *listener)
        if command:
            try:
                self.writer = subprocess.Popen(
                    [*command, pipe],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    env=self.env,
                    bufsize=0,
                    start_new_session=True,
                )
                self.wait_writer(b"R", min(deadline, time.monotonic() + 12))
            except (OSError, RuntimeError):
                self.stop_writer()
        if self.writer is None:
            log.warning(
                "Persistent Writer unavailable. Use the command converter for this slot."
            )

    def probe(self, deadline):
        # Load the Word import filter and Changa before the first preview.
        from docx import Document

        probe = self.root / "ready.docx"
        document = Document()
        document.add_paragraph().add_run("وثق / Wathiq").font.name = "Changa"
        document.save(probe)
        method = self.export(probe, self.root, deadline, writer_pdf=True)
        if not probe.with_suffix(".pdf").read_bytes().startswith(b"%PDF-"):
            raise RuntimeError("LibreOffice produced an invalid readiness PDF")
        return method

    def disconnected(self):
        if self.writer is not None:
            return self.writer.poll() is not None
        # No data can be pending between jobs. EOF also makes the socket readable.
        return self.channel is not None and bool(
            select.select([self.channel], [], [], 0)[0]
        )

    def wait_writer(self, expected, deadline):
        reader = self.channel if self.channel is not None else self.writer.stdout
        while True:
            if self.process.poll() is not None:
                raise WorkerExited("LibreOffice exited during Writer export")
            if select.select([reader], [], [], min(0.2, remaining(deadline)))[0]:
                try:
                    status = (
                        reader.recv(1) if self.channel is not None else reader.read(1)
                    )
                except ConnectionError as exc:
                    raise WorkerExited("Writer connection closed") from exc
                if not status:
                    raise WorkerExited("Writer connection closed")
                if status != expected:
                    raise RuntimeError("Writer export failed")
                return

    def embedded_preview(self, source):
        return source.suffix.lower() in self.preview_filters

    def export(self, source, output, deadline, *, writer_pdf=False):
        embedded = self.channel is not None and (
            writer_pdf or self.embedded_preview(source)
        )
        if embedded or (writer_pdf and self.writer is not None):
            target = output / source.with_suffix(".pdf").name
            request = f"{source.as_uri()}\n{target.as_uri()}\n".encode("ascii")
            try:
                if embedded:
                    self.channel.settimeout(remaining(deadline))
                    mode = b"picklist\n" if writer_pdf else b"preview\n"
                    self.channel.sendall(mode + request)
                elif self.writer.stdin.write(request) != len(request):
                    raise WorkerExited("Incomplete Writer request")
            except ConnectionError as exc:
                raise WorkerExited("Writer connection closed") from exc
            self.wait_writer(b"K", deadline)
            if not target.is_file():
                raise RuntimeError("Missing Writer PDF")
            return "pyuno" if embedded else "persistent"
        self.forward(source, output, deadline, writer_pdf)
        return "command"

    def forward(self, source, output, deadline, writer_pdf):
        # The short-lived CLI forwards this command to the private profile owner.
        with subprocess.Popen(
            [
                *self.options,
                "--convert-to",
                _WRITER_PDF if writer_pdf else "pdf",
                "--outdir",
                str(output),
                str(source),
            ],
            env=self.env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ) as client:
            try:
                while client.poll() is None:
                    if self.process.poll() is not None:
                        raise WorkerExited("LibreOffice worker exited during export")
                    try:
                        client.wait(timeout=min(0.2, remaining(deadline)))
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if client.poll() is None:
                    client.kill()
            if self.process.poll() is not None:
                raise WorkerExited("LibreOffice worker exited during export")
        if (
            client.returncode
            or not (output / source.with_suffix(".pdf").name).is_file()
        ):
            raise RuntimeError("LibreOffice could not complete the PDF export")


def serve_job(conn, resident):
    with ExitStack() as locks:
        try:
            conn.settimeout(5)
            marker, fds, flags, _ = socket.recv_fds(conn, 1, 16)
            for fd in fds:
                locks.callback(os.close, fd)
            if marker != b"J" or flags & socket.MSG_CTRUNC:
                raise ValueError("Invalid conversion request")
            with conn.makefile("rb") as reader:
                source, output, deadline, writer_pdf = json.loads(reader.read(16384))
            started = time.monotonic()
            if deadline <= started:
                reply = b"Conversion queue deadline expired\n"
            elif resident.process.poll() is not None:
                raise WorkerExited("LibreOffice exited before export")
            else:
                method = resident.export(
                    Path(source), Path(output), deadline, writer_pdf=writer_pdf
                )
                reply = f"OK {started} {time.monotonic()} {method}\n".encode("ascii")
        except WorkerExited:
            finished = time.monotonic()
            resident.stop()
            (Path(output) / (Path(source).stem + ".pdf")).unlink(missing_ok=True)
            log.warning(
                "LibreOffice worker exited during conversion; releasing slot for recovery"
            )
            reply = f"WORKER_EXITED {started} {finished} failed\n".encode("ascii")
        except (
            TypeError,
            ValueError,
            OSError,
            RuntimeError,
            subprocess.SubprocessError,
        ) as exc:
            resident.stop()  # Stop work before releasing any inherited disposition fence.
            log.warning("LibreOffice export failed (%s)", type(exc).__name__)
            reply = b"LibreOffice conversion failed or timed out\n"
    try:
        conn.sendall(reply)
    except OSError:
        pass  # Caller closed during conversion.


def serve_slot(listener, resident, stopped, ready):
    try:
        while not stopped.is_set():
            dead = resident.process is None or resident.process.poll() is not None
            if dead or resident.disconnected():
                try:
                    resident.start(time.monotonic() + 30)
                except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                    resident.stop()
                    log.warning(
                        "LibreOffice readiness export unavailable (%s)",
                        type(exc).__name__,
                    )
                    ready.set()
                    stopped.wait(10)
                    continue
            ready.set()
            try:
                conn, _ = listener.accept()
            except socket.timeout:
                continue
            with conn:
                serve_job(conn, resident)
    finally:
        resident.stop()


def supervise(control, count, binary):
    # This spawned process does not inherit Uvicorn logging configuration.
    logging.basicConfig(level=logging.INFO)
    # A separate process holds job fences even if an individual ASGI process exits.
    with (
        tempfile.TemporaryDirectory(prefix="wathiq-office-", dir="/tmp") as directory,
        socket.socket(socket.AF_UNIX) as listener,
    ):
        address = str(Path(directory) / "jobs")
        listener.bind(address)
        listener.listen(socket.SOMAXCONN)
        listener.settimeout(0.25)
        stopped = threading.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: stopped.set())
        threads = []
        readiness = []
        try:
            for index in range(count):
                resident = Resident(Path(directory) / str(index), binary)
                ready = threading.Event()
                readiness.append(ready)
                thread = threading.Thread(
                    target=serve_slot, args=(listener, resident, stopped, ready)
                )
                thread.start()
                threads.append(thread)
            for ready in readiness:
                ready.wait()
            control.send(address)
            while not stopped.is_set():
                if wait(
                    [control, multiprocessing.parent_process().sentinel], timeout=0.5
                ):
                    break
        finally:
            stopped.set()
            for thread in threads:
                thread.join()
            control.close()


@contextmanager
def launcher_pool(count, binary):
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe()
    supervisor = ctx.Process(
        target=supervise, args=(child, count, binary), name="wathiq-office-pool"
    )
    supervisor.start()
    child.close()
    previous = os.environ.pop(_ENDPOINT, None)
    try:
        if not parent.poll(45):
            raise RuntimeError("LibreOffice pool supervisor failed to start")
        os.environ[_ENDPOINT] = parent.recv()
        yield
    finally:
        os.environ.pop(_ENDPOINT, None)
        if previous is not None:
            os.environ[_ENDPOINT] = previous
        parent.close()
        supervisor.join()
