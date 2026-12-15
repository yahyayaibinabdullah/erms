"""Collect framed scanner input. Review and confirmation are separate actions."""
import asyncio
from functools import partial
from html import escape
import json
from uuid import UUID, uuid4

from nicegui import ui

from .api_client import ApiError
from .i18n_catalogue import render_message, strip_diagnostic_metadata
from .locale_services import current_locale_context
from .physical_space_context import dialog_footer, dialog_title, space_identity
from .physical_bulk_dialogs import show_review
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


def label_print_sheet(label, kind, heading, lines, language):
    """Print four copies of the registered label on one A4 sheet."""
    direction = "rtl" if language.split("-")[0] == "ar" else "ltr"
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


def print_dialog(label, retire=None, on_retired=None):
    is_space = bool(label.get("space_type"))
    heading = label.get("name") or label["code"]
    addresses = () if label.get("kind") == "box" else (label.get("address"), label.get("home"))
    lines = list(dict.fromkeys(value for value in addresses if value and value != heading))
    kind = t(label["space_type"]) if is_space else ""
    with ui.dialog() as dialog, ui.card().props("data-scan-label").classes("w-[620px] max-w-full gap-4"):
        dialog_title(dialog,t("scan_print"),"print")
        with ui.column().classes("w-full rounded-lg border border-slate-300 bg-white text-slate-900 p-4 gap-3"):
            with ui.row().classes("detail-action-row w-full items-center justify-between gap-3"):
                with ui.column().classes("min-w-0 gap-1"):
                    if kind:
                        ui.label(kind).classes("text-sm text-slate-600")
                    ui.label(heading).classes("text-xl font-semibold break-words").props("dir=auto")
                    for line in lines:
                        ui.label(line).props("dir=ltr").classes("font-mono text-sm break-all")
                ui.image(label["qr"]).props("fit=contain").classes("w-24 h-24")
            ui.image(label["bars"]).props("fit=contain").classes("w-full h-16")
            ui.label(label["payload"]).props("dir=ltr data-scan-identifier").classes("w-full text-center font-mono text-xs break-all")

        async def print_now():
            try:
                lang, _ = current_locale_context()
            except RuntimeError:
                lang = "en"
            doc = label_print_sheet(label, kind, heading, lines, lang)
            await ui.run_javascript("""const f=document.createElement('iframe');f.style.cssText='position:fixed;width:1px;height:1px;border:0';
                f.onload=()=>{f.contentWindow.onafterprint=()=>f.remove();f.contentWindow.focus();f.contentWindow.print();};
                f.srcdoc="""+json.dumps(doc)+";document.body.appendChild(f);")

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
            ui.button(t("close"),on_click=dialog.close).props("flat no-caps")
            ui.button(t("scan_print"),icon="print",on_click=print_now).props("no-caps")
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


async def workbench(browser,node):
    api=browser.api
    site=f"{BASE}/sites/{node['site_id']}/scan-sessions"
    state={}
    reviewed={}
    lock=asyncio.Lock()
    options=["reprint"]
    if node["can_move"]:
        options+=["move","replace"]
    if node["can_administer"]:
        options.insert(0,"inventory")

    def path():
        return BASE+"/scan-sessions/"+state["id"]

    def message(exc):
        feedback.set_text(error_text(exc,browser.error_text))

    async def request(method,url,**kwargs):
        try:
            return await api.request(method,url,**kwargs)
        except ApiError as exc:
            message(exc)
            return None

    def show(result):
        if not result or not dialog.value:
            return
        state.clear()
        state.update(result)
        chooser.set_visibility(False)
        recent_host.set_visibility(False)
        board.set_visibility(True)
        step=state["step"]
        caption.set_text(t("scan_action_"+state["action"])+" · "+t("scan_step_"+step))
        frame.set_visibility(step in ("space","items","old_box","new_box","badge"))
        if frame.visible:
            frame.run_method("focus")
        reason.set_visibility(step=="review" and state["action"] in ("move","replace"))
        incomplete.set_visibility(step=="items" and state["action"]=="inventory")
        detail.clear()
        proof.clear()
        reviewed.clear()
        with detail:
            if state["space_address"]:
                ui.label(state["space_address"]).props("dir=ltr")
            if state["action"]=="move":
                ui.label(t(state["mode"]))
            if state["worker"]:
                ui.label(t("scan_worker")+" · "+state["worker"])
            ui.label(t("scan_count")+" · "+str(state["count"])).props("data-scan-count")
            flags(state)
            for r in state["items"]:
                with ui.row().classes("w-full items-center gap-3"):
                    ui.label(r["code"]).props("dir=ltr").classes("font-mono")
                    if r.get("box_code"):
                        ui.label(r["box_code"]).props("dir=ltr")
                    if step=="items" and state["action"]=="move" and r["kind"]=="aggregation" and state["box_choices"]:
                        options={b["id"]:b["code"] for b in state["box_choices"]}
                        ui.select(options,value=r["group_box_id"] if r["group_box_id"] in options else None,
                            label=t("group_in_box"),on_change=partial(pack,r["id"])).props("outlined clearable").classes("min-w-48")
                    if r["outcome"]:
                        ui.badge(t("scan_"+r["outcome"]))
                    for address in dict.fromkeys((r["expected_address"],r["address"],r["destination"])):
                        if address:
                            ui.label(display_location(address)).props("dir=ltr")
                if step=="done" and state["action"]=="inventory" and r["kind"]=="aggregation" and r["outcome"] in ("elsewhere","unscanned") and node["can_move"]:
                    ui.button(t("scan_correct"),on_click=partial(correct_location,browser,state["id"],r["id"])).props("flat")
            if page_no[0] or state["has_more"]:
                browser.pager(page_no[0],state["has_more"],load_page)
            with ui.row():
                if step=="items":
                    ui.button(t("scan_finish"),on_click=partial(transition,"finish"))
                    if state["action"]=="move":
                        ui.button(t("scan_another"),on_click=partial(transition,"destination")).props("outline")
                if step=="review":
                    ui.button(t("review"),on_click=preview)
                    if state["action"]!="replace":
                        ui.button(t("scan_resume_items"),on_click=partial(transition,"resume")).props("flat")
                if step not in ("done","cancelled"):
                    ui.button(t("scan_discard"),on_click=partial(transition,"cancel")).props("flat")
            if state.get("label"):
                print_dialog(state["label"])
        if result.get("feedback"):
            feedback.set_text(t(result["feedback"]))

    def flags(data):
        for k in ("limited","manifest_changed","incomplete"):
            if data.get(k):
                ui.label(t("scan_"+k)).classes("text-amber-900")
        if data.get("unresolved"):
            ui.label(t("scan_unresolved")+" · "+str(data["unresolved"]))

    async def pack(unit,event):
        async with lock:
            show(await request("PUT",path()+f"/packing/{unit}",json=dict(box_id=event.value,version=state["version"])))

    async def transition(action):
        async with lock:
            page_no[0]=0
            result=await request("POST",path()+"/step",json=dict(version=state["version"],action=action,incomplete=bool(incomplete.value)))
            show(result)

    async def framed(event):
        async with lock:
            if not state or not dialog.value:
                return
            body=dict(event.args,event_id=str(uuid4()),version=state["version"])
            try:
                result=await api.request("POST",path()+"/input",json=body)
            except ApiError as exc:
                if exc.status_code not in (0,502,503,504):
                    message(exc)
                    return
                result=await request("POST",path()+"/input",json=body)
            page_no[0]=0
            show(result)

    async def preview():
        async with lock:
            submitted=dict(version=state["version"],reason=reason.value or "")
            result=await request("POST",path()+"/review",json=submitted)
            if not result or not dialog.value:
                return
            reviewed.update(submitted,token=result["token"],command_id=str(uuid4()))
            proof.clear()
            with proof:
                if result.get("effects"):
                    if state["action"]=="replace":
                        ui.label(result["effects"]["old_code"]+" → "+result["effects"]["replacement_code"]).props("dir=ltr")
                    show_review(result["effects"])
                flags(result)
                ui.button(t("scan_confirm"),on_click=save).props("data-scan-confirm")

    async def save():
        async with lock:
            if not reviewed or reviewed["reason"]!=(reason.value or "") or reviewed["version"]!=state["version"]:
                feedback.set_text(t("scan_changed"))
                return
            result=await request("POST",path()+"/confirm",json=reviewed.copy())
            if result:
                proof.clear()
                show(result)
                if result["step"]=="done":
                    feedback.set_text(t("scan_step_done"))

    async def load_page(n):
        async with lock:
            page_no[0]=n
            result=await request("GET",path(),params={"offset":25*n})
            show(result)

    async def reopen(key):
        page_no[0]=0
        show(await request("GET",BASE+"/scan-sessions/"+key))

    async def create():
        async with lock:
            if state:
                return
            show(await request("PUT",site+"/"+str(uuid4()),json=dict(action=action.value,mode=mode.value,subtree=subtree.value)))

    async def list_previous(n=0):
        result=await request("GET",site,params={"offset":25*n})
        if not result or not dialog.value:
            return
        recent_host.clear()
        with recent_host:
            for s in result["items"]:
                ui.button(t("scan_action_"+s["action"])+" · "+t("scan_step_"+s["step"])+" · "+browser.format_time(s["created_at"]),
                          on_click=partial(reopen,s["id"])).props("flat no-caps")
            if n or result["has_more"]:
                browser.pager(n,result["has_more"],list_previous)

    page_no=[0]
    with ui.dialog() as dialog,ui.card().props("data-scan-workbench").classes("w-[720px] max-w-full"):
        ui.label(t("scan_workbench")).classes("text-xl font-semibold")
        feedback=ui.label().props('role=status aria-live=polite').classes("text-primary")
        with ui.column().classes("w-full") as chooser:
            action=ui.select({k:t("scan_action_"+k) for k in options},value=options[0],label=t("bulk_mode")).props("outlined").classes("w-full")
            mode=ui.select({k:t(k) for k in ("move","home","relocate")},value="move",label=t("bulk_mode")).props("outlined").classes("w-full")
            mode.bind_visibility_from(action,"value",lambda v:v=="move")
            subtree=ui.checkbox(t("scan_subtree"))
            subtree.bind_visibility_from(action,"value",lambda v:v=="inventory")
            with ui.row():
                ui.button(t("scan_begin"),on_click=create)
                label_button(api,"worker",None,browser.error_text)
            ui.label(t("scan_recover")).classes("font-semibold")
        recent_host=ui.column().classes("w-full")
        with ui.column().classes("w-full") as board:
            caption=ui.label().classes("text-lg font-semibold")
            frame=ui.input(t("scan_input")).props('outlined autocomplete=off input-class="text-left" data-scan-frame').classes("w-full")
            frame.props(':input-style="{direction: \'ltr\'}"')
            frame.on("keydown",framed,js_handler=FRAME)
            reason=ui.textarea(t("move_reason")).props("outlined").classes("w-full")
            incomplete=ui.checkbox(t("scan_partial"))
            detail=ui.column().classes("w-full")
            proof=ui.column().classes("w-full")
        board.set_visibility(False)
        ui.button(t("close"),on_click=dialog.close).props("flat")
    dialog.open()
    await list_previous()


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
        reason=ui.textarea(t("move_reason")).props("outlined").classes("w-full")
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
