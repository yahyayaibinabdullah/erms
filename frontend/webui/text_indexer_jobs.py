"""Show one read-only page of indexing jobs in the Health section."""
from nicegui import ui

from .api_client import ApiError
from .i18n_catalogue import render_message, render_message_plain


def _reason(code):
    return render_message({
        "no_workers": "index_jobs.reason.no_workers",
        "format": "index_jobs.reason.format",
        "version": "index_jobs.reason.version",
        "scheduled": "index_jobs.reason.scheduled",
        "reserved": "index_jobs.reason.reserved",
        "waiting": "index_jobs.reason.waiting",
        "processing": "index_jobs.reason.processing",
        "expired": "index_jobs.reason.expired",
    }[code])


def _source(trigger):
    return render_message_plain({
        "upload": "index_jobs.source.upload",
        "replacement": "index_jobs.source.replacement",
        "manual_component": "index_jobs.source.component",
        "manual_record": "index_jobs.source.record",
        "backfill": "index_jobs.source.backfill",
        "retry": "index_jobs.source.retry",
        "config_change": "index_jobs.source.configuration",
    }[trigger])


def _job_rows(page, backlog_age, format_timestamp):
    # Keep each disclosure and its facts together. Only one job can be open.
    disclosures = []

    def toggle(selected):
        for control, details, icon in disclosures:
            expanded = control is selected and not details.visible
            control.props(f'aria-expanded="{str(expanded).lower()}"')
            details.set_visibility(expanded)
            icon.set_name("expand_less" if expanded else "expand_more")

    columns = "grid grid-cols-[minmax(3rem,1fr)_minmax(0,6fr)_minmax(4rem,2fr)_1.25rem] items-center gap-2 w-full px-3 py-2"
    with ui.column().classes("w-full gap-0 border border-slate-200 rounded-lg overflow-hidden"):
        with ui.element("div").classes(columns + " bg-blue-50 font-semibold text-xs text-slate-600"):
            ui.label(render_message("index_jobs.job"))
            ui.label(render_message(
                "index_jobs.file_record" if any(item["digital_component_id"] for item in page["items"])
                else "components.record.file_type"
            ))
            ui.label(render_message("index_jobs.age"))
        for job in page["items"]:
            component = job["digital_component_id"]
            mime = job["mime_type"] or render_message("webui.render_failure_diagnostics.label.unknown_2bc639ca")
            with ui.element("button").props("type=button aria-expanded=false").classes(
                columns + " index-job-row border-t border-slate-200 cursor-pointer hover:bg-blue-50 text-start text-sm"
            ) as control:
                ui.label(f"#{job['job_id']}").props("dir=ltr").classes(
                    "justify-self-start font-semibold text-primary break-all"
                )
                with ui.column().classes("min-w-0 gap-0"):
                    ui.label(job["component_name"] if component else mime).props("dir=auto").classes(
                        "font-semibold break-all"
                    )
                    if component:
                        ui.label(job["record_number"] or "—").props("dir=ltr").classes("text-xs text-slate-600 break-all")
                    else:
                        ui.label(render_message("index_jobs.restricted")).classes("text-xs text-slate-600")
                ui.label(backlog_age(job["age_seconds"]))
                icon = ui.icon("expand_more", color="primary").props("aria-hidden=true")
            with ui.element("div").classes(
                "index-job-facts grid grid-cols-2 sm:grid-cols-3 gap-3 w-full p-3 bg-slate-50"
            ) as details:
                source = _source(job["trigger"])
                if component:
                    source = render_message("index_jobs.component_source", source=source, component=component)
                fields = [
                    (render_message("index_jobs.queued"), format_timestamp(job["queued_at"])),
                    (render_message("index_jobs.source"), source),
                    (render_message("components.record.file_type"), mime),
                    (render_message("index_jobs.attempts"), str(job["attempt_no"])),
                    (render_message("index_jobs.eligible"), render_message(
                        "index_jobs.worker_count", count=job["eligible_workers"], total=page["active_workers"])),
                    (render_message("index_jobs.status"), render_message(
                        "webui.select_text_indexers.text.waiting_418a4e06" if job["status"] == "queued"
                        else "webui.select_text_indexers.text.processing_c1ea7da0")),
                ]
                for label, value in fields:
                    with ui.column().classes("gap-0 min-w-0"):
                        ui.label(label).classes("text-xs text-slate-600")
                        ui.label(value).props("dir=auto").classes("text-sm font-semibold break-words")
                ui.label(_reason(job["reason"])).classes("col-span-full text-sm text-slate-700")
            details.set_visibility(False)
            control.props["aria-controls"] = f"c{details.id}"
            control.on("click", lambda _, button=control: toggle(button))
            disclosures.append((control, details, icon))


def attach_job_details(overview, cards, api, direction, format_timestamp, backlog_age, error_message):
    """Keep requests local to this instance of the Health section."""
    host = ui.card().classes("index-job-detail detail-surface shadow-none p-5 w-full gap-4")
    host.set_visibility(False)
    generation = 0
    selected = None
    rtl = direction() == "rtl"

    def close():
        nonlocal generation, selected
        generation += 1
        host.clear()
        host.set_visibility(False)
        overview.set_visibility(True)
        if selected:
            cards[selected].run_method("focus")
        selected = None

    async def load(view, offset=0):
        nonlocal generation, selected
        generation += 1
        request = generation
        selected = view
        overview.set_visibility(False)
        host.clear()
        host.set_visibility(True)
        with host:
            with ui.row().classes("flex w-full gap-3 items-center", remove="row"):
                back = ui.button(
                    render_message("webui.select_text_indexers.label.health_58ba42bd"),
                    icon="arrow_forward" if rtl else "arrow_back", on_click=close,
                ).props("outline no-caps dense").classes("index-job-back")
                heading = ui.label().classes("text-lg font-semibold")
                ui.space()
                observed = ui.label().classes("text-xs text-slate-500")
            body = ui.column().classes("w-full gap-3").props("aria-live=polite")
            with body, ui.row().classes("items-center gap-2"):
                ui.spinner(size="sm")
                ui.label(render_message("index_jobs.loading"))
        back.run_method("focus")
        try:
            page = await api.text_indexer_jobs(view=view, limit=10, offset=offset)
        except ApiError as error:
            if request == generation and not host.is_deleted:
                body.clear()
                with body:
                    ui.label(error_message(error)).classes("text-negative").props("role=alert")
                    ui.button(render_message("webui.select_text_indexers.button.try_again_f7ef4536"),
                              icon="refresh", on_click=lambda: load(view, offset)).props("outline no-caps")
            return
        if request != generation or host.is_deleted:
            return

        total = page["total"]
        heading.text = render_message(
            "index_jobs.waiting" if view == "waiting" else "index_jobs.blocking", count=total,
        )
        observed.text = format_timestamp(page["observed_at"])
        body.clear()
        with body:
            rows = page["items"]
            if not rows:
                ui.label(render_message("index_jobs.empty" if not total else "index_jobs.changed"))
                if total:
                    ui.button(render_message("webui.select_text_indexers.button.refresh_489c8018"),
                              icon="refresh", on_click=lambda: load(view)).props("outline no-caps")
                return
            reasons = {item["reason"] for item in rows}
            common = len(reasons) == 1 and total == len(rows)
            with ui.row().classes(
                "flex w-full no-wrap items-start rounded-lg p-3 gap-2 border "
                + ("bg-amber-50 border-amber-200" if common else "bg-blue-50 border-blue-100"), remove="row",
            ):
                ui.icon("info", color="primary")
                with ui.column().classes("gap-1 min-w-0"):
                    if common:
                        ui.label(_reason(rows[0]["reason"])).classes("font-semibold")
                    ui.label(render_message(
                        "index_jobs.blocking_summary", waiting=page["waiting"], processing=page["processing"],
                    ) if view == "blocking" else render_message(
                        "index_jobs.waiting_summary", workers=page["active_workers"],
                    )).classes("text-sm")
            _job_rows(page, backlog_age, format_timestamp)
            end = offset + len(rows)
            if offset or end < total:
                with ui.row().classes("flex w-full items-center justify-end gap-2", remove="row"):
                    ui.label(render_message("index_jobs.page", start=offset+1, end=end, total=total))
                    ui.button(render_message("webui.select_text_indexers.button.previous_0509bae7"),
                              icon="chevron_right" if rtl else "chevron_left",
                              on_click=lambda: load(view, max(0, offset-10))).props(
                                  "flat dense no-caps").set_enabled(offset > 0)
                    ui.button(render_message("webui.select_text_indexers.button.next_0e31089e"),
                              icon="chevron_left" if rtl else "chevron_right",
                              on_click=lambda: load(view, end)).props("flat dense no-caps").set_enabled(end < total)

    host.on("keydown.escape.stop", close)
    for view, tile in cards.items():
        tile.on("click", lambda _, target=view: load(target))
