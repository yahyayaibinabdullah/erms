"""Collect framed scanner input. Review and confirmation are separate actions."""
import asyncio
from datetime import datetime, timezone
from functools import partial
from html import escape
import json
from uuid import UUID, uuid4

from nicegui import ui

from .api_client import ApiError
from .i18n_catalogue import render_message, strip_diagnostic_metadata
from .locale_services import current_locale_context
from .physical_space_context import dialog_footer, dialog_title, space_identity
from .physical_location_controls import display_location
from .physical_space_messages import SPACE_MESSAGE_KEYS, space_text as t

BASE="/api/v1/physical-spaces"
FRAME="""event => {
    if (event.key !== 'Enter' || event.isComposing) return;
    event.preventDefault(); event.stopPropagation();
    const input=event.target, value=input.value.trim();
    if (!value) return;
    input.value=''; input.dispatchEvent(new Event('input',{bubbles:true}));
    emit({value:value, observed_at:new Date().toISOString()});
}"""


def error_text(error,fallback):
    key=error.detail.get("code") if isinstance(error.detail,dict) else ""
    return t(key) if key in SPACE_MESSAGE_KEYS else fallback(error)


def aggregation_sheet(label, language, direction):
    """Use the same four copies for the sheet preview and the printer."""
    copy = (
        '<article><header>'
        f'<strong dir="ltr">{escape(label["code"])}</strong>'
        f'<img class="qr" alt="" src="{escape(label["qr"], quote=True)}"></header>'
        f'<img class="bars" alt="" src="{escape(label["bars"], quote=True)}">'
        f'<div dir="ltr">{escape(label["payload"])}</div></article>'
    )
    return (
        f'<!doctype html><html lang="{escape(language, quote=True)}" dir="{direction}"><head><meta charset="utf-8">'
        """<style>
        @page { size: A4 portrait; margin: 12mm; }
        * { box-sizing: border-box; }
        html { font-size: 1mm; }
        body { margin: 0; color: black; background: white; }
        main { width: 186rem; }
        article { height: 60rem; padding-inline: 8rem; break-inside: avoid;
                  display: flex; flex-direction: column; justify-content: center; gap: 2rem; }
        article + article { margin-block-start: 10rem; }
        header { display: flex; align-items: center; justify-content: space-between; gap: 6rem; }
        strong { font: bold 6rem/1.15 sans-serif; overflow-wrap: anywhere; }
        .qr { flex: none; width: 32rem; height: 32rem; }
        .bars { width: 100%; height: auto; }
        article div { font: 4rem/1.2 monospace; text-align: center; }
        @media screen {
            html { font-size: calc(100vw / 210); }
            body { padding: 12rem; }
        }
        </style></head><body><main>""" + copy * 4 + "</main></body></html>"
    )


def label_print_sheet(label, kind, heading, lines, language):
    """Print four copies of the registered label on one A4 sheet."""
    direction = "rtl" if language.split("-")[0] == "ar" else "ltr"
    if label.get("kind") == "aggregation":
        return aggregation_sheet(label, language, direction)
    addresses = "".join(f'<div class="address" dir="ltr">{escape(line)}</div>' for line in lines)
    copy = (
        '<article><div class="content"><div class="details">'
        f'<div>{escape(strip_diagnostic_metadata(kind))}</div><strong dir="auto">{escape(heading)}</strong>'
        f'{addresses}</div>'
        f'<div class="identifier"><img class="bars" alt="" src="{escape(label["bars"], quote=True)}">'
        f'<div dir="ltr">{escape(label["payload"])}</div></div></div>'
        f'<img class="qr" alt="" src="{escape(label["qr"], quote=True)}"></article>'
    )
    return (
        f'<!doctype html><html lang="{escape(language, quote=True)}" dir="{direction}"><head><meta charset="utf-8">'
        """<style>
        @page { size: A4 portrait; margin: 12mm; }
        * { box-sizing: border-box; }
        body { margin: 0; color: black; background: white; font: 10pt/1.25 sans-serif; }
        main { width: 186mm; }
        article { height: 60mm; display: flex; gap: 6mm; align-items: center;
                  padding-inline: 3mm; break-inside: avoid; }
        article + article { margin-block-start: 10mm; }
        .content { flex: 1; min-width: 0; }
        .details { max-height: 36mm; overflow-wrap: anywhere; }
        strong { font-size: 1.3em; }
        .address { font: .9em/1.2 monospace; text-align: match-parent; }
        img { display: block; }
        .qr { flex: none; width: 30mm; height: 30mm; }
        .identifier { text-align: center; font: 9pt/1.2 monospace; }
        .bars { width: 100%; height: auto; margin-block: 2mm 1mm; }
        </style></head><body><main>"""
        + copy * 4 + """</main><script>
        // Fit long names and addresses in the space above the barcode.
        const details = document.querySelector('.details');
        let points = 10;
        while (details.scrollHeight > details.clientHeight && points > 1) {
            points *= 0.9;
            details.style.fontSize = points + 'pt';
        }
        for (const other of document.querySelectorAll('.details')) {
            other.style.fontSize = details.style.fontSize;
        }
        </script></body></html>"""
    )


async def print_registered_label(label, kind, heading, lines=()):
    try:
        lang, _ = current_locale_context()
    except RuntimeError:
        lang = "en"
    doc = label_print_sheet(label, kind, heading, lines, lang)
    await ui.run_javascript("""const f=document.createElement('iframe');f.style.cssText='position:fixed;width:1px;height:1px;border:0';
        f.onload=()=>{f.contentWindow.onafterprint=()=>f.remove();f.contentWindow.focus();f.contentWindow.print();};
        f.srcdoc="""+json.dumps(doc)+";document.body.appendChild(f);")


def print_dialog(label, retire=None, on_retired=None):
    is_space = bool(label.get("space_type"))
    aggregation = label.get("kind") == "aggregation"
    heading = label["code"] if aggregation else label.get("name") or label["code"]
    addresses = (label.get("address"), label.get("home")) if is_space else ()
    lines = list(dict.fromkeys(value for value in addresses if value and value != heading))
    kind = t(label["space_type"]) if is_space else ""
    def toggle_preview():
        if not sheet.default_slot.children:
            lang, _ = current_locale_context()
            with sheet:
                frame = ui.element("iframe").props('sandbox="" data-label-sheet').classes(
                    "w-full max-w-[394px] border border-slate-400").style("aspect-ratio:210/297")
                frame.props["title"] = t("scan_sheet", size="A4")
                frame.props["srcdoc"] = label_print_sheet(label, kind, heading, lines, lang)
        show = not sheet.visible
        sheet.set_visibility(show)
        single.set_visibility(not show)
        title.set_text(t("scan_preview_title", size="A4") if show else t("scan_print"))
        preview.set_text(t("scan_single") if show else t("scan_sheet", size="A4"))

    width = "w-full !max-w-[668px] sm:px-6" if aggregation else "w-[620px] max-w-full"
    with ui.dialog() as dialog, ui.card().props("data-scan-label").classes(width + " gap-4"):
        if aggregation:
            with ui.row().classes("detail-action-row w-full items-center gap-3 border-b border-slate-200 pb-4"):
                ui.icon("print", size="23px").classes("rounded-xl bg-blue-50 p-3 text-primary")
                title = ui.label(t("scan_print")).classes("grow text-xl font-bold")
                ui.button(icon="close", on_click=dialog.close).props("flat round dense").props["aria-label"] = t("close")
            sheet = ui.column().classes("w-full items-center")
            sheet.set_visibility(False)
        else:
            dialog_title(dialog,t("scan_print"),"print")
        with ui.column().classes("w-full rounded-lg border border-slate-300 bg-white text-slate-900 p-4 gap-3") as single:
            with ui.row().classes("detail-action-row w-full items-center justify-between gap-3 flex-nowrap"):
                with ui.column().classes("min-w-0 gap-1 flex-1"):
                    if kind:
                        ui.label(kind).classes("text-sm text-slate-600")
                    ui.label(heading).classes("text-xl font-bold break-words max-sm:text-base" if aggregation else
                                              "text-xl font-semibold break-words").props("dir=ltr" if aggregation else "dir=auto")
                    for line in lines:
                        ui.label(line).props("dir=ltr").classes("font-mono text-sm break-all")
                ui.image(label["qr"]).props("fit=contain").classes("shrink-0 w-20 h-20 sm:w-28 sm:h-28" if aggregation else "w-24 h-24")
            ui.image(label["bars"]).props("fit=contain").classes("w-full h-16")
            ui.label(label["payload"]).props("dir=ltr data-scan-identifier").classes(
                "w-full text-center font-mono text-xs break-all max-sm:text-[10px]")

        with dialog_footer():
            if retire:
                async def confirm_retire():
                    if not confirm.enabled:
                        return
                    confirm.disable()
                    cancel.disable()
                    try:
                        retired = await retire()
                    finally:
                        confirm.enable()
                        cancel.enable()
                    if retired:
                        warning.close()
                        dialog.close()
                        if on_retired:
                            await on_retired()
                with ui.dialog().props("persistent") as warning, ui.card().props("data-retire-confirm").classes("w-[520px] max-w-full gap-4"):
                    ui.label(t("scan_retire")).classes("text-xl font-semibold")
                    if is_space:
                        space_identity(label)
                    else:
                        ui.label(heading).props("dir=auto").classes("font-semibold")
                    ui.label(t("scan_retire_warning")).classes("rounded-lg bg-amber-50 p-3 text-amber-950")
                    with dialog_footer():
                        cancel = ui.button(render_message("common.action.cancel"),on_click=warning.close).props("flat no-caps autofocus")
                        confirm = ui.button(t("scan_retire"),color="negative",on_click=confirm_retire).props("no-caps")
                ui.button(t("scan_retire"),on_click=warning.open).props("flat no-caps").classes("me-auto")
            if aggregation:
                preview = ui.button(t("scan_sheet", size="A4"), icon="visibility", on_click=toggle_preview).props("flat no-caps")
            else:
                ui.button(t("close"),on_click=dialog.close).props("flat no-caps")
            ui.button(t("scan_print"),icon="print",on_click=partial(print_registered_label, label, kind, heading, lines)).props("no-caps")
    dialog.on("hide", dialog.delete)
    dialog.open()


def label_button(api,kind,key,fallback,*,can_retire=False):
    client = ui.context.client
    async def open_label():
        path=BASE+"/labels/"+kind+(f"/{key}" if key else "")
        try:
            data=await api.request("POST",path)
        except ApiError as exc:
            ui.notify(error_text(exc,fallback),color="negative")
            return
        async def retire():
            try:
                await api.request("POST",path+"/retire",json={"identifier":str(UUID(hex=data["payload"].split("-")[-1]))})
                return True
            except ApiError as exc:
                ui.notify(error_text(exc,fallback),color="negative")
                return False
        with client.content:
            print_dialog(data,retire if can_retire else None,on_retired=open_label)
    return ui.button(t("scan_badge_print" if kind=="worker" else "scan_print"),icon="qr_code",on_click=open_label).props("flat dense")


async def workbench(browser, node):
    """Keep one input for successive frames. The server owns each staged operation."""
    from . import physical_scan_views as view
    from .physical_location_views import BODY, FLAT, FOOT, LINE, MUTED, OUTLINE, PRIMARY, action_row, note

    site = f"{BASE}/sites/{node['site_id']}/scan-sessions"
    state = {}
    reviewed = {}
    lock = asyncio.Lock()
    page = 0
    options = ["reprint"]
    if node["can_move"]:
        options = ["move", "replace", *options]
    if node["can_administer"]:
        options.insert(0, "inventory")

    def path():
        return BASE + "/scan-sessions/" + state["id"]

    def feedback(text="", error=False):
        status.set_text(text)
        status.classes(replace="w-full px-6 pb-2 shrink-0 text-sm font-medium " + ("text-negative" if error else "text-teal-800"))
        status.set_visibility(bool(text))

    async def request(method, url, **kwargs):
        try:
            return await browser.api.request(method, url, **kwargs)
        except ApiError as exc:
            if dialog.value:
                feedback(error_text(exc, browser.error_text), True)
            return None

    def mode():
        if state["action"] == "inventory":
            return "tree" if state["subtree"] else "only"
        return state["mode"]

    def choose(value):
        if lock.locked() or "id" in state:
            return
        if state["action"] == "inventory":
            state["subtree"] = value == "tree"
        else:
            state["mode"] = value
        paint()

    def begin(action):
        if action not in options or state:
            return
        state.update(action=action, mode="move", subtree=action=="inventory", count=0, items=[], worker=None,
                     space_address=None, step={"replace":"old_box", "reprint":"items"}.get(action, "space"))
        frame.set_value("")
        reason.set_value("")
        incomplete.set_value(False)
        paint()

    async def load_page(number):
        async with lock:
            result = await request("GET", path(), params={"offset":25 * number})
            if result:
                await show(result, number)

    async def pack(unit, event):
        async with lock:
            result = await request("PUT", path() + f"/packing/{unit}",
                                   json=dict(box_id=event.value, version=state["version"]))
            if result:
                if page:
                    result = await request("GET", path(), params={"offset":25 * page})
                await show(result, page)

    async def transition(action):
        async with lock:
            if not dialog.value:
                return
            if "id" not in state:
                if action == "cancel":
                    await reset()
                return
            result = await request("POST", path() + "/step", json=dict(
                version=state["version"], action=action, incomplete=bool(incomplete.value)))
            if result and action == "cancel":
                await reset()
            else:
                await show(result)

    async def discard():
        if "id" not in state and not frame.value:
            await reset()
            return
        with ui.dialog() as warning, ui.card().classes("w-[430px] max-w-full gap-3"):
            dialog_title(warning, t("scanner_discard_title"), "warning_amber")
            ui.label(t("scanner_discard_hint"))
            async def accept():
                warning.close()
                await transition("cancel")
            with dialog_footer():
                ui.button(render_message("common.action.cancel"), on_click=warning.close).props("flat no-caps autofocus")
                ui.button(t("scan_discard"), color="negative", on_click=accept).props(PRIMARY + " data-scan-discard")
        warning.on("hide", warning.delete)
        warning.open()

    async def framed(event):
        await submit(event.args)

    async def typed():
        value = (frame.value or "").strip()
        if value:
            frame.set_value("")
            await submit(dict(value=value, observed_at=datetime.now(timezone.utc).isoformat()))

    async def submit(observation):
        async with lock:
            if not dialog.value or not state or not hero.visible:
                return
            if "id" not in state:
                data = {k:state[k] for k in ("action", "mode", "subtree")}
                session = await request("PUT", site + "/" + str(uuid4()), json=data)
                if not session or not dialog.value:
                    return
                state.update(session)
                paint()
            body = dict(observation, event_id=str(uuid4()), version=state["version"])
            try:
                result = await browser.api.request("POST", path() + "/input", json=body)
            except ApiError as exc:
                if not dialog.value:
                    return
                if exc.status_code not in (0, 502, 503, 504):
                    feedback(error_text(exc, browser.error_text), True)
                    frame.run_method("focus")
                    return
                result = await request("POST", path() + "/input", json=body)
            await show(result)

    def requires_check():
        return state["action"] == "move" and state["mode"] == "relocate"

    async def preview():
        async with lock:
            await get_review()

    def movement_note():
        return (reason.value or "").strip() if reason.visible else ""

    async def get_review():
        submitted = dict(version=state["version"])
        if note := movement_note():
            submitted["reason"] = note
        elif state["action"] == "replace":
            feedback(t("scan_reason"), True)
            return
        result = await request("POST", path() + "/review", json=submitted)
        if not result or not dialog.value:
            return
        reviewed.clear()
        reviewed.update(submitted, token=result["token"], command_id=str(uuid4()))
        feedback()
        reason.props("readonly")
        if result.get("effects"):
            detail.clear()
            with detail:
                view.effects(result["effects"])
        else:
            flags.clear()
            with flags:
                view.flags({**state, **result})
            flags.set_visibility(bool(list(flags)))
        check.set_visibility(requires_check())
        check.set_value(False)
        actions()

    def edit():
        reviewed.clear()
        paint()

    async def save():
        async with lock:
            if not reviewed or reviewed.get("reason", "") != movement_note() or reviewed["version"] != state["version"]:
                feedback(t("scan_changed"), True)
                return
            if requires_check() and not check.value:
                feedback(t("confirm_physical"), True)
                return
            payload = dict(reviewed, physical_confirmed=requires_check() and check.value)
            result = await request("POST", path() + "/confirm", json=payload)
            await show(result)

    async def show(result, number=0):
        nonlocal page
        if not result or not dialog.value:
            return
        page = number
        state.clear()
        state.update(result)
        reviewed.clear()
        if state["incomplete"]:
            incomplete.set_value(True)
        paint()
        if state["step"] == "review" and state["action"] == "inventory":
            await get_review()
        if state.get("label"):
            print_dialog(state["label"])

    def actions():
        footer.clear()
        step = state["step"]
        action = state["action"]
        with footer:
            if step in ("done", "cancelled"):
                ui.button(t("scanner_new"), icon="qr_code_scanner", on_click=reset).props(FLAT)
                ui.button(t("close"), icon="check", on_click=dialog.close).props(PRIMARY)
                return
            ui.button(t("scan_discard"), on_click=discard, color="blue-grey-8").props(FLAT)
            with action_row().classes("items-center gap-2 ms-auto justify-end"):
                if step == "items":
                    if action == "move":
                        another = bool(state["count"])
                        ui.button(t("scan_another" if another else "loc_change"), icon="add" if another else "edit",
                                  on_click=partial(transition,"destination")).props(OUTLINE)
                    finish = ui.button(t("scan_finish"), on_click=partial(transition,"finish")).props(PRIMARY)
                    finish.set_enabled("id" in state and (action == "inventory" or bool(state["count"])))
                elif step == "review":
                    if action != "replace":
                        ui.button(t("scan_resume_items"), on_click=partial(transition,"resume")).props(OUTLINE)
                    if not reviewed:
                        ui.button(t("scanner_review"), on_click=preview).props(PRIMARY)
                    else:
                        label = "scan_confirm"
                        if action in ("move", "replace"):
                            ui.button(t("edit"), icon="edit", on_click=edit).props(FLAT)
                        if action == "inventory":
                            label = "scanner_save"
                        if action == "move":
                            label = "scanner_confirm_home" if state["mode"] == "home" else "scanner_confirm_move"
                        confirm = ui.button(t(label), icon="check", on_click=save).props(PRIMARY + " data-scan-confirm")
                        if requires_check():
                            confirm.bind_enabled_from(check, "value")
                else:
                    if step=="space" and action=="move" and state["space_address"]:
                        ui.button(t("scan_resume_items"), on_click=partial(transition,"resume")).props(OUTLINE)
                    label = "scanner_verify" if step == "badge" else "scanner_continue"
                    with ui.button(t(label), on_click=typed).props(PRIMARY).bind_enabled_from(
                            frame, "value", lambda v: bool(v and v.strip())):
                        ui.icon("arrow_forward", size="18px").classes("ms-2 rtl:rotate-180")

    def paint():
        # Keep the client language when the option that sent the event is removed.
        with board:
            paint_step()

    def paint_step():
        step, action = state["step"], state["action"]
        guided = action in ("inventory", "move")
        inventory = action == "inventory"
        title.set_text(t("scan_action_" + action))
        kicker.set_visibility(True)
        chooser.set_visibility(False)
        board.set_visibility(True)
        footer.set_visibility(True)
        steps.clear()
        if guided and step != "cancelled":
            with steps:
                view.progress(step, inventory)
        context.clear()
        with context:
            if step == "done":
                view.receipt(state)
            if guided and step == "space" and "id" not in state:
                view.choices(inventory, mode(), choose)
            else:
                view.metadata(state)
            if step == "review" and action == "move":
                note(t("scanner_" + mode() + "_review"), warning=requires_check())
        hero.set_visibility(step in ("space", "items", "old_box", "new_box", "badge"))
        if hero.visible:
            pic, heading, hint, field = view.prompt(step, action, mode(), bool(state["count"]))
            art.set_name(view.picture(pic))
            instruction.set_text(t(heading))
            guidance.set_text(t(hint))
            frame.set_label(t(field))
            frame.run_method("focus")
        feedback_key = state.get("feedback")
        feedback(t(feedback_key) if feedback_key and feedback_key != "scan_accepted" else "", True)
        flags.clear()
        with flags:
            view.flags(state)
        incomplete.set_visibility(inventory and step == "items")
        required = action == "replace"
        reason.set_visibility(step == "review" and (required or (action == "move" and mode() != "move")))
        reason.set_label(t("move_reason") + (" *" if required else ""))
        reason.props["aria-required"] = required
        reason.props(remove="readonly")
        check.set_visibility(False)
        flags.set_visibility(bool(list(flags)))
        detail.clear()
        with detail:
            if inventory and step in ("review", "done"):
                view.totals(state)
            if step != "cancelled" and (state["items"] or step == "items" or page):
                correction = partial(correct_location, browser, state["id"]) if (
                    step == "done" and inventory and node["can_move"]) else None
                view.listing(state, pack, correction)
                more = state.get("has_more", False)
                if inventory and step in ("items", "badge"):
                    more = state["count"] > 25 * (page + 1)
                if page or more:
                    browser.pager(page, more, load_page)
        detail.set_visibility(bool(list(detail)))
        actions()

    async def reopen(key):
        async with lock:
            if state:
                return
            reason.set_value("")
            incomplete.set_value(False)
            await show(await request("GET", BASE + "/scan-sessions/" + key))

    async def list_previous(number=0):
        result = await request("GET", site, params={"offset":25 * number})
        if not result or not dialog.value:
            return
        recent.clear()
        with recent:
            if result["items"]:
                ui.label(t("scan_recover")).classes(view.HEADING)
            for session in result["items"]:
                label = " · ".join((t("scan_action_"+session["action"]), t("scan_step_"+session["step"]),
                                    browser.format_time(session["created_at"])))
                ui.button(label, icon="history", on_click=partial(reopen,session["id"])).props(FLAT)
            if number or result["has_more"]:
                browser.pager(number, result["has_more"], list_previous)

    async def reset():
        state.clear()
        reviewed.clear()
        steps.clear()
        with chooser:
            title.set_text(t("scan_workbench"))
        kicker.set_visibility(False)
        board.set_visibility(False)
        hero.set_visibility(False)
        footer.set_visibility(False)
        feedback()
        chooser.set_visibility(True)
        await list_previous()

    with ui.dialog() as dialog, ui.card().props("data-scan-workbench").classes(
            "w-full !max-w-[710px] !max-h-[94vh] flex-nowrap gap-0 p-0 rounded-xl overflow-hidden"):
        title, kicker = view.header(dialog, node)
        steps = ui.column().classes("w-full gap-0 shrink-0")
        with ui.column().classes(BODY) as chooser:
            ui.label(t("scan_begin")).classes(view.HEADING)
            with ui.grid(columns=None).classes("w-full grid-cols-1 sm:grid-cols-2 gap-2"):
                for key in options:
                    ui.button(t("scan_action_" + key), icon=view.ACTIONS[key], on_click=partial(begin, key)).props(
                        f"outline no-caps align=left data-scan-action={key}").classes("rounded-lg min-h-[52px]")
            label_button(browser.api, "worker", None, browser.error_text).props("no-caps")
            recent = ui.column().classes("w-full gap-1 border-t border-slate-200 pt-3")
        with ui.column().classes(BODY) as board:
            context = ui.column().classes("w-full gap-2")
            with action_row().classes(view.PANEL + " bg-gradient-to-r rtl:bg-gradient-to-l from-sky-50 to-slate-50 flex-col sm:flex-row") as hero:
                art = view.illustration("destination")
                with ui.column().classes("w-full sm:flex-1 min-w-0 gap-1"):
                    instruction = ui.label().classes("font-bold text-lg leading-tight")
                    guidance = ui.label().classes(MUTED)
                    frame = ui.input(placeholder=t("scanner_code")).props(
                        'outlined stack-label autocomplete=off autocapitalize=off spellcheck=false data-scan-frame bg-color=white'
                    ).classes("w-full mt-2")
                    frame.props(':input-style="{direction: \'ltr\',textAlign: \'match-parent\'}"')
                    with frame.add_slot("prepend"):
                        ui.icon("qr_code_scanner", color="primary", size="22px")
                    with frame.add_slot("append"):
                        ui.button(icon="keyboard_return", on_click=typed).props("flat dense round").props["aria-label"] = t("scan_input")
                    frame.on("keydown", framed, js_handler=FRAME)
            flags = ui.column().classes("w-full gap-1")
            detail = ui.column().classes("w-full gap-2")
            incomplete = ui.checkbox(t("scan_partial"))
            reason = ui.textarea(t("move_reason")).props("outlined rows=2 maxlength=2000 data-scan-reason").classes("w-full")
            check = ui.checkbox(t("scanner_check")).props("data-scan-physical")
        status = ui.label().props("role=status aria-live=polite").classes("px-6 pb-2 shrink-0")
        footer = action_row().classes(FOOT)
    dialog.on("hide", dialog.delete)
    dialog.open()
    await reset()


async def correct_location(browser,session_id,unit):
    from .physical_location_controls import movement_fields,changed_locations
    api=browser.api
    path=f"/api/v1/aggregations/{unit}"
    try:
        row=await api.get("aggregations",unit)
    except ApiError as exc:
        ui.notify(error_text(exc,browser.error_text),color="negative")
        return
    reviewed={}
    with ui.dialog() as dialog,ui.card().classes("w-[580px] max-w-full"):
        ui.label(t("scan_correct")+" · "+row["aggregation_number"]).classes("font-semibold")
        fields=movement_fields(api,row,unit=True,error_text=browser.error_text)
        reason=ui.textarea(t("move_reason")+" *").props("outlined aria-required=true").classes("w-full")
        feedback=ui.label().props("role=status")
        async def preview():
            changes=changed_locations(fields,row)
            reviewed.clear()
            save_button.disable()
            try:
                result=await api.request("POST",path+"/location-preview",json=changes)
            except ApiError as exc:
                feedback.set_text(error_text(exc,browser.error_text))
                return
            feedback.set_text(" · ".join([display_location(result["current_address"]),display_location(result["assigned_address"]),
                t("affected_locations")+" "+str(result["affected_descendant_count"])]))
            reviewed.update(changes=changes,token=result["review_token"],key=str(uuid4()))
            save_button.enable()
        async def save():
            if changed_locations(fields,row)!=reviewed.get("changes") or not (reason.value or "").strip():
                feedback.set_text(t("scan_reason"))
                return
            try:
                await api.request("POST",f"{BASE}/scan-sessions/{session_id}/corrections/{unit}",
                    json=dict(reviewed["changes"],review_token=reviewed["token"],reason=reason.value),
                    headers={"If-Match":str(row["version"]),"Idempotency-Key":reviewed["key"]})
            except ApiError as exc:
                feedback.set_text(error_text(exc,browser.error_text))
                return
            dialog.close()
            ui.notify(t("bulk_saved"))
        with ui.row():
            ui.button(t("close"),on_click=dialog.close).props("flat")
            ui.button(t("review"),on_click=preview)
            save_button=ui.button(t("confirm_assignment"),on_click=save)
            save_button.disable()
    dialog.open()


async def inventory_evidence(browser,space,key):
    with ui.dialog() as dialog,ui.card().classes("w-[600px] max-w-full"):
        ui.label(t("scan_details")).classes("text-lg font-semibold")
        host=ui.column().classes("w-full")
        ui.button(t("close"),on_click=dialog.close).props("flat")
    async def load(n):
        try:
            data=await browser.api.request("GET",f"{BASE}/nodes/{space}/inventories/{key}",params={"offset":25*n})
        except ApiError as exc:
            ui.notify(error_text(exc,browser.error_text),color="negative")
            return
        if not dialog.value:
            return
        host.clear()
        with host:
            ui.label(data["worker"]+" · "+browser.format_time(data["completed_at"]))
            for k in ("incomplete","manifest_changed","limited"):
                if data[k]:
                    ui.label(t("scan_"+k))
            if data["unresolved"]:
                ui.label(t("scan_unresolved")+" · "+str(data["unresolved"]))
            for r in data["items"]:
                with ui.card().props("flat bordered").classes("w-full gap-1"):
                    ui.label(r["code"]).props("dir=ltr")
                    ui.label(t("scan_"+r["outcome"]))
                    for address in dict.fromkeys((r["expected_address"],r["observed_address"])):
                        if address:
                            ui.label(address).props("dir=ltr")
                    for k in ("observed","recorded"):
                        if r[k+"_at"]:
                            ui.label(t("scan_"+k)+" · "+browser.format_time(r[k+"_at"]))
            if n or data["has_more"]:
                browser.pager(n,data["has_more"],load)
    dialog.open()
    await load(0)
