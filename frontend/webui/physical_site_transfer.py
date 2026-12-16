"""Export a Site or review a Site file before import."""

import json
from tempfile import SpooledTemporaryFile
from uuid import uuid4

import httpx
from nicegui import run, ui

from .api_client import ApiError
from .i18n_catalogue import render_message
from .physical_scan_workbench import error_text
from .physical_space_context import dialog_footer, dialog_title, space_identity
from .physical_space_browser import BASE
from .physical_space_dialogs import option, text_field
from .physical_space_messages import space_text as t
from .physical_transfer_progress import transfer_dialog

PAGE_SIZE = 25
# A complete Site transfer can take longer than an ordinary page request.
TRANSFER_TIMEOUT = httpx.Timeout(30, connect=5, read=300)


def export_dialog(browser, node):
    with (
        ui.dialog() as dialog,
        ui.card().props("data-site-export").classes("w-[620px] max-w-full gap-4"),
    ):
        dialog_title(dialog, t("transfer_export"), "download")
        space_identity(node)
        ui.label(t("export_references")).classes("font-semibold")
        ui.label(t("transfer_privacy"))
        with ui.column().classes("gap-1 w-full"):
            security = ui.checkbox(t("transfer_include_security"), value=False)
            ui.label(t("export_security_hint")).classes("text-sm text-slate-600 ps-10")
            ui.separator()
            contact = ui.checkbox(t("transfer_include_contact"), value=False)
            ui.label(t("export_contact_hint")).classes("text-sm text-slate-600 ps-10")
        feedback = ui.label().classes("text-negative")

        confirmation = {}

        async def download():
            if not button.enabled:
                return
            button.disable()
            button.props("loading")
            key = confirmation.setdefault((security.value, contact.value), str(uuid4()))
            try:
                data = await browser.api.request(
                    "POST",
                    f"{BASE}/sites/{node['id']}/export",
                    headers={"Prefer": "respond-async", "Idempotency-Key": key},
                    json={
                        "include_security": security.value,
                        "include_contact": contact.value,
                    },
                )
                if browser.active() and dialog.value:
                    dialog.close()
                    transfer_dialog(browser, data)
            except ApiError as exc:
                if browser.active() and dialog.value:
                    feedback.text = error_text(exc, browser.error_text)
            finally:
                if not button.is_deleted:
                    button.props(remove="loading")
                    button.enable()

        with dialog_footer():
            ui.button(
                render_message("common.action.cancel"), on_click=dialog.close
            ).props("flat no-caps")
            button = ui.button(
                t("transfer_prepare"), icon="download", on_click=download
            )
    dialog.open()


def _copy_upload(stream, maximum):
    target = SpooledTemporaryFile(max_size=1024 * 1024)
    try:
        while block := stream.read(1024 * 1024):
            if target.tell() + len(block) > maximum:
                target.close()
                return None
            target.write(block)
        target.seek(0)
        return target
    except BaseException:
        target.close()
        raise


async def import_dialog(browser):
    revision = browser.revision
    try:
        maximum = (
            await browser.api.request("GET", BASE + "/transfers", params={"limit": 1})
        )["max_bytes"]
    except ApiError as exc:
        if browser.current(revision):
            ui.notify(browser.error_text(exc), type="negative")
        return
    if not browser.current(revision):
        return
    choices = {"security": {}, "blank_overrides": {}}
    file = {}
    state = {"review": None, "key": None, "busy": False, "revision": 0}

    def alive():
        return browser.active() and dialog.value and not dialog.is_deleted

    def enable_preview():
        preview.set_enabled(
            bool(file and choices.get("creating_role_id") and not state["busy"])
        )

    def invalidate():
        state.update(review=None, key=None, revision=state["revision"] + 1)
        confirm.disable()
        enable_preview()

    def changed(field, value, child=None):
        if child is None:
            if choices.get(field) == value:
                return
            choices[field] = value
        else:
            if choices[field].get(child) == value:
                return
            if value is None:
                choices[field].pop(child, None)
            else:
                choices[field][child] = value
        invalidate()

    def watch(control, field, child=None):
        control.on_value_change(lambda e: changed(field, e.value or None, child))
        return control

    def discard_file():
        state.pop("upload", None)
        previous = file.pop("content", None)
        if previous and not state["busy"]:
            previous.close()
        file.clear()

    def clear_file():
        discard_file()
        choices.clear()
        choices.update(security={}, blank_overrides={}, creating_role_id=role.value)
        invalidate()
        panel.clear()

    async def upload_file(event):
        clear_file()
        ticket = object()
        state["upload"] = ticket
        content = await run.io_bound(_copy_upload, event.content, maximum)
        if not alive() or state.get("upload") is not ticket:
            if content:
                content.close()
            return
        if content is None:
            problem.text = t("transfer_limit")
            return
        file.update(content=content, name=event.name)
        enable_preview()
        problem.text = ""

    def rejected():
        clear_file()
        problem.text = t("transfer_limit")

    def show(view, start):
        panel.clear()
        with panel:
            ui.label(view["site_name"]).classes("text-lg font-semibold")
            ui.badge(t("draft"), color="amber-9")
            ui.label(t("transfer_draft"))
            ui.label(view["site_code"]).props("dir=ltr").classes("font-mono")
            ui.label(
                " · ".join(
                    f'{t(kind)} ({view["counts"].get(kind, 0)})'
                    for kind in view["levels"]
                )
            )
            codes = {i["code"] for i in view["issues"]}
            for issue in view["issues"]:
                suffix = issue.get("ref") or issue.get("count")
                ui.label(
                    t("transfer_" + issue["code"]) + (f" · {suffix}" if suffix else "")
                ).classes("text-negative")
            if "site_conflict" in codes or choices.get("site_code"):
                watch(
                    text_field("transfer_site_code", view["site_code"], technical=True),
                    "site_code",
                )
            with ui.expansion(t("site_settings"), icon="settings").classes("w-full"):
                for key, value in view["settings"].items():
                    if key == "contact_email":
                        continue
                    if key == "box_usage":
                        value = t(value)
                    elif isinstance(value, list):
                        value = ", ".join(map(str, value))
                    ui.label(
                        f'{t(key)} · {value if value is not None else t("not_recorded")}'
                    )
            ui.label(t("transfer_references")).classes("font-semibold")

            def mapping(row, kind, label, field, child=None):
                dest = row["target"]
                ui.label(
                    " · ".join(
                        str(x)
                        for x in [
                            t(label),
                            row["source"],
                            t("transfer_" + row["status"]),
                            dest["name"] if dest else None,
                        ]
                        if x
                    )
                ).props("dir=auto")
                if row["status"] != "matched":
                    ctrl = option(
                        browser,
                        kind,
                        label,
                        dest["id"] if dest else None,
                        dest["name"] if dest else None,
                    )
                    watch(ctrl, field, child)

            mapping(view["contact"], "contacts", "contact", "contact_id")
            for row in view["security"]:
                key = row["source"]
                mapping(
                    row,
                    "security",
                    "security",
                    "security" if key is not None else "blank_security_id",
                    key,
                )
            ui.label(t("transfer_spaces") + f' ({view["total"]})').classes(
                "font-semibold"
            )
            for node in view["spaces"]:
                with ui.column().classes("w-full border-b pb-1 gap-0"):
                    ui.label(node["address"]).props("dir=ltr").classes(
                        "font-mono break-all"
                    )
                    parts = [t(node["type"]), node["name"]]
                    if node["deactivated"]:
                        parts.append(t("inactive"))
                    if node["security"]:
                        parts.append(node["security"]["name"])
                    ui.label(" · ".join(parts)).props("dir=auto")
                    if node["source_security"] is None:

                        def override(n=node):
                            target = n["security"]
                            with (
                                ui.dialog() as sub,
                                ui.card().classes("w-[420px] max-w-full"),
                            ):
                                ui.label(n["address"]).props("dir=ltr")
                                ctrl = option(
                                    browser,
                                    "security",
                                    "security",
                                    target["id"] if target else None,
                                    target["name"] if target else None,
                                )

                                def apply(value):
                                    changed("blank_overrides", value, n["ref"])
                                    sub.close()
                                    problem.text = t("transfer_review_again")

                                ui.button(
                                    t("transfer_use_default"),
                                    on_click=lambda: apply(None),
                                ).props("flat")
                                ui.button(
                                    render_message("common.action.save"),
                                    on_click=lambda: apply(ctrl.value),
                                )
                                ui.button(
                                    render_message("common.action.cancel"),
                                    on_click=sub.close,
                                ).props("flat")
                            sub.open()

                        ui.button(t("transfer_override"), on_click=override).props(
                            "flat dense"
                        )
            with ui.row():
                if start:
                    ui.button(
                        t("previous"),
                        on_click=lambda: request(max(0, start - PAGE_SIZE)),
                    ).props("flat")
                if start + PAGE_SIZE < max(view["total"], view["security_count"]):
                    ui.button(
                        t("next"), on_click=lambda: request(start + PAGE_SIZE)
                    ).props("flat")

    async def request(start=0, save=False):
        if state["busy"] or not alive():
            return
        if not file or not choices.get("creating_role_id"):
            problem.text = t("transfer_required")
            return
        review = state["review"]
        if save and not review:
            return
        revision = state["revision"]
        state["busy"] = True
        preview.disable()
        confirm.disable()
        problem.text = ""
        options = json.dumps(choices).encode("utf-8")
        data = {}
        files = {"file": (file["name"], file["content"], "application/json")}
        # A large set of individual replacements can exceed the multipart text limit.
        if len(options) > 512 * 1024:
            files["options"] = ("options.json", options, "application/json")
        else:
            data["options"] = options.decode("utf-8")
        extra = {"timeout": TRANSFER_TIMEOUT}
        working.text = t("transfer_uploading" if save else "transfer_reading")
        spinner.set_visibility(True)
        upload.disable()
        if save:
            dialog.props("persistent")
            cancel.disable()
            data["token"] = review
            extra["headers"] = {
                "Idempotency-Key": state["key"],
                "Prefer": "respond-async",
            }
        try:
            result = await browser.api.request(
                "POST",
                BASE + "/imports/" + ("confirm" if save else "preview"),
                files=files,
                data=data,
                params={} if save else {"offset": start, "limit": PAGE_SIZE},
                _cancellable_read=not save,
                **extra,
            )
            if not alive():
                return
            if save:
                dialog.close()
                transfer_dialog(browser, result)
            elif revision == state["revision"]:
                token = result["token"] if result["ready"] else None
                if token != review:
                    state["key"] = str(uuid4()) if token else None
                state["review"] = token
                show(result, start)
        except ApiError as exc:
            if alive():
                if exc.status_code in (403, 409, 422):
                    invalidate()
                problem.text = error_text(exc, browser.error_text)
        finally:
            state["busy"] = False
            if not alive():
                files["file"][1].close()
            if alive():
                working.text = ""
                spinner.set_visibility(False)
                upload.enable()
                dialog.props(remove="persistent")
                cancel.enable()
                enable_preview()
                confirm.set_enabled(bool(state["review"]))

    with (
        ui.dialog() as dialog,
        ui.card()
        .props("data-site-import")
        .classes("w-full max-w-2xl max-h-[90vh] overflow-auto"),
    ):
        ui.label(t("transfer_import")).classes("text-xl font-semibold")
        ui.label(t("transfer_hint"))
        role = option(browser, "creating-roles", "creating_role")
        watch(role, "creating_role_id")
        upload = (
            ui.upload(
                label=t("transfer_file"),
                on_upload=upload_file,
                on_rejected=rejected,
                auto_upload=True,
                max_file_size=maximum,
                max_files=1,
            )
            .props('accept=".json"')
            .classes("w-full")
        )
        upload.on("removed", clear_file)
        with (
            ui.row()
            .classes("detail-action-row w-full items-center gap-2")
            .props("role=status")
        ):
            spinner = ui.spinner(size="20px")
            spinner.set_visibility(False)
            working = ui.label().classes("empty:hidden")
        panel = ui.column().classes("w-full")
        problem = ui.label().props('role="status"').classes("text-negative")
        with ui.row():
            cancel = ui.button(
                render_message("common.action.cancel"), on_click=dialog.close
            ).props("flat")
            preview = ui.button(t("transfer_preview"), on_click=lambda: request())
            preview.disable()
            confirm = ui.button(
                t("transfer_confirm"), on_click=lambda: request(save=True)
            )
            confirm.disable()
    dialog.on("hide", discard_file)
    dialog.open()
