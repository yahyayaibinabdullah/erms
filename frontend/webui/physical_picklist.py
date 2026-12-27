"""Show one picklist page. Print all selected items from the approved Word layout."""

import asyncio
from base64 import b64encode
from functools import partial
import json
from nicegui import ui

from .api_client import ApiError
from .locale_services import current_locale_context
from .physical_request_group_views import refs
from .physical_request_views import BASE, LINE, arrow, tr
from .physical_scan_workbench import error_text
from .physical_space_messages import space_text as t

MODULE = "import('/static/physical-spaces/picklist.mjs')"


async def preview(page, rows, parent, button):
    if not button.enabled:
        return
    key = rows[0]["request_id"]
    selection = dict(lines=refs(rows), zone=current_locale_context()[1])
    content = None
    task = None

    def active():
        return page.active() and parent.value and dialog.value and not tray._deleted

    def close(event):
        nonlocal content
        if event.value:
            return
        if task and not task.done():
            task.cancel()
        content = None
        if not button._deleted:
            button.enable()

    def download():
        if content and active() and pdf_button.enabled:
            ui.download(content, f"picklist-{key}.pdf", "application/pdf")

    def change(event):
        ui.run_javascript(f"{MODULE}.then(m=>m.show('{target}',{int(event.value)}))")
        ui.run_javascript(
            f"document.getElementById('{target}')?.parentElement.scrollTo(0,0)"
        )

    async def load():
        nonlocal content
        try:
            content = await page.api.request(
                "POST",
                f"{BASE}/groups/{key}/picklist/print",
                json=selection,
                timeout=90,
                _cancellable_read=True,
            )
        except ApiError as exc:
            if active():
                loading.set_visibility(False)
                with tray:
                    error.text = error_text(exc, page.on_error)
            return
        if not active():
            return
        try:
            raw = json.dumps(b64encode(content).decode("ascii"))
            with tray:
                count = await ui.run_javascript(
                    f"return {MODULE}.then(m=>m.open('{target}',{raw})).catch(()=>0)",
                    timeout=30,
                )
        except TimeoutError:
            count = 0
        if not active():
            return
        loading.set_visibility(False)
        if not count:
            error.text = tr("pick_convert")
            return
        with pages:
            ui.pagination(
                1, count, value=1, direction_links=True, on_change=change
            ).props("dense :max-pages=5 boundary-numbers data-print-pages")
        pdf_button.enable()
        print_button.enable()

    with (
        page.container,
        ui.dialog().on_value_change(close) as dialog,
        ui.card()
        .classes(
            "physical-request-dialog !max-w-[860px] w-full max-h-[92vh] flex-nowrap gap-2 p-4 rounded-xl"
        )
        .props("data-pick-preview"),
    ):
        with ui.row().classes("w-full items-center gap-2"):
            ui.button(
                tr("group_picklist"),
                icon="arrow_back" if arrow() == "chevron_right" else "arrow_forward",
                on_click=dialog.close,
            ).props("flat no-caps data-preview-back")
            ui.label(tr("pick_preview")).classes("font-bold text-lg")
            ui.space()
            pdf_button = ui.button(
                tr("pick_pdf"), icon="download", on_click=download,
            ).props("outline no-caps data-pick-pdf")
            pdf_button.disable()
            print_button = ui.button(tr("pick_print"), icon="print").props(
                "unelevated no-caps data-pick-print"
            )
            print_button.disable()
        with ui.row().classes("w-full items-center justify-between"):
            ui.label(f'{tr("request")} #{key} · A4 · {tr("pick_paper")}').classes(
                "text-sm text-slate-600"
            )
            pages = ui.row().classes("items-center gap-1")
        with ui.row().classes("w-full items-center justify-center gap-3 py-6").props(
            "role=status data-pick-loading"
        ) as loading:
            ui.spinner()
            ui.label(tr("pick_preparing"))
        error = ui.label().props("role=alert").classes("text-negative empty:hidden")
        with ui.element("div").classes(
            "w-full min-h-0 overflow-y-auto bg-slate-100 p-3 rounded-lg"
        ) as tray:
            sheet = (
                ui.element("div")
                .classes("w-full max-w-[740px] mx-auto shadow-sm")
                .props("data-pick-paper")
            )
            target = f"c{sheet.id}"
        print_button.on(
            "click", js_handler=f"()=>{MODULE}.then(m=>m.print('{target}'))"
        )
        ui.label(tr("pick_no_change")).classes("text-xs text-slate-600")
    button.disable()
    dialog.on("hide", dialog.delete)
    dialog.open()
    task = asyncio.create_task(load())
    try:
        await task
    except asyncio.CancelledError:
        if active():
            raise


def pick_list(page, rows, first, checked, refresh):
    offset = 0
    busy = False
    total = len(rows)
    key = rows[0]["request_id"]

    def update():
        n = len(checked)
        progress.text = f"{n} / {total} · " + tr("group_picked")
        meter.value = n / total
        mark_all.text = tr("group_clear" if n == total else "group_mark")
        refresh()

    def mark(k, event):
        if event.value:
            checked.add(k)
        else:
            checked.discard(k)
        update()

    def toggle():
        if len(checked) == total:
            checked.clear()
        else:
            checked.update(r["id"] for r in rows)
        draw(current)
        update()

    async def load(start=0, scan=False):
        nonlocal busy, offset
        if busy:
            return
        busy = True
        number = (code.value or "").strip() if scan else None
        try:
            result = await page.api.request(
                "POST",
                f"{BASE}/groups/{key}/picklist",
                json=dict(lines=refs(rows), offset=start, code=number),
                _cancellable_read=True,
            )
        except ApiError as exc:
            if not panel._deleted:
                error.text = error_text(exc, page.on_error)
            return
        finally:
            busy = False
            if scan and not code._deleted:
                code.value = ""
                code.run_method("focus")
        if panel._deleted or not page.active():
            return
        error.text = ""
        if scan:
            match = result.get("matched")
            if match is None:
                error.text = tr("group_unknown")
                return
            if match in checked:
                error.text = tr("pick_duplicate")
            checked.add(match)
        offset = result["offset"]
        draw(result["items"])
        update()

    def draw(items):
        nonlocal current
        current = items
        grid.clear()
        with grid:
            stop = None
            for row in items:
                if stop != row.get("pick_stop", 1):
                    stop = row.get("pick_stop", 1)
                    with ui.row().classes(
                        "w-full bg-sky-50 items-center px-3 py-2 gap-2 text-sm font-bold text-sky-900"
                    ):
                        ui.badge(str(stop), color="primary").props("rounded")
                        ui.label(row["pick_address"] or "—").props("dir=ltr").classes(
                            "break-all"
                        )
                        ui.space()
                        if row["pick_box"]:
                            ui.icon("inventory_2", size="17px")
                            ui.label(row["pick_box"]).props("dir=ltr")
                k = row["id"]
                with ui.row().classes(LINE + " px-3 py-2 border-t border-slate-100"):
                    box = ui.checkbox(
                        value=k in checked, on_change=partial(mark, k)
                    ).props("dense data-pick-unit")
                    box.props["aria-label"] = row["title"]
                    ui.icon("folder", color="primary", size="19px").classes(
                        "rounded-md bg-blue-50 p-2"
                    )
                    with ui.column().classes("min-w-0 flex-1 gap-0"):
                        ui.label(row["title"]).props("dir=auto").classes(
                            "font-bold text-sm max-w-full break-words"
                        )
                        ui.label(row["aggregation_number"]).props("dir=ltr").classes(
                            "text-xs text-primary font-semibold"
                        )
                    if (
                        row["unit_code"]
                        and row["unit_code"] != row["aggregation_number"]
                    ):
                        ui.label(row["unit_code"]).props("dir=ltr").classes("font-bold")
        if total > 5:
            pager.clear()
            with pager:
                ui.label(
                    tr(
                        "review_range",
                        first=offset + 1,
                        last=offset + len(items),
                        total=total,
                    )
                )
                ui.pagination(
                    1,
                    (total + 4) // 5,
                    value=offset // 5 + 1,
                    direction_links=True,
                    on_change=lambda e: load((e.value - 1) * 5),
                ).props("dense :max-pages=5 boundary-numbers data-pick-pager")

    current = first
    with ui.column().classes("w-full gap-2").props("data-picklist") as panel:
        with ui.row().classes("w-full items-center gap-2"):
            code = (
                ui.input(tr("group_scan"))
                .classes("flex-1 min-w-[175px]")
                .props(
                    """outlined dense autocomplete=off data-manual-code :input-style="{direction:'ltr'}" """
                )
            )
            with code.add_slot("prepend"):
                ui.icon("qr_code_scanner", color="primary")
            code.on("keydown.enter.prevent", partial(load, 0, True))
            ui.button(
                tr("group_check"), icon="check", on_click=partial(load, 0, True)
            ).props("outline no-caps")
        error = ui.label().classes("text-negative empty:hidden").props("role=alert")
        with ui.row().classes("w-full gap-2 items-center"):
            ui.label(tr("pick_items")).classes("font-bold")
            progress = (
                ui.label()
                .props("role=status data-picked-count")
                .classes("text-xs text-slate-600")
            )
            ui.space()
            mark_all = ui.button(on_click=toggle).props(
                "no-caps flat dense data-mark-all"
            )
        meter = ui.linear_progress(value=0, show_value=False, size="6px").props(
            "rounded"
        )
        grid = ui.column().classes(
            "w-full gap-0 border border-slate-200 rounded-lg overflow-hidden"
        )
        pager = ui.row().classes(
            "w-full items-center justify-between text-sm empty:hidden"
        )
        draw(first)
        update()
    return panel
