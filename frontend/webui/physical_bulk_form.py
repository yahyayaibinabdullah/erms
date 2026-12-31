"""Select the group and its destinations. Confirm only the proposal that the server reviewed."""

from functools import partial
from uuid import uuid4

from nicegui import ui

from . import physical_location_views as view
from .api_client import ApiError
from .physical_bulk_dialogs import BASE
from .physical_bulk_review import MovementReview
from .physical_bulk_items import ItemPicker
from .physical_bulk_picker import choices, heading, pages_bar, pick_space
from .physical_location_controls import display_location
from .physical_space_messages import space_text as t

MODES = (
    ("move", "mo_only", "swap_horiz"),
    ("home", "bulk_home", "home"),
    ("relocate", "bulk_relocate", "map"),
)
MATCH = {"current": "current_claim", "assigned": "home_claim", "both": "both_claims"}
STRATEGIES = (
    ("relative", "bulk_relative", "account_tree"),
    ("available", "bulk_available", "auto_awesome"),
)
SIZE = 5


def key(row):
    return row["kind"], row["id"]


def target(row, destination):
    return dict(
        kind=row["kind"],
        id=row["id"],
        destination_id=destination["id"],
        address=destination["address"],
        code=row["code"],
    )


class Assignment:
    """Keep the source, the explicit mappings and the recommendation evidence together."""

    def __init__(self, node):
        self.source = dict(
            node,
            address=node["full_address"],
            name=(node.get("localized") or node)["name"],
            is_terminal=node["space_type"] == (node.get("levels") or ["slot"])[-1],
        )
        self.mode = "move"
        self.method = "source"
        self.subtree = True
        self.match = "current"
        self.selected = {}
        self.details = {}
        self.grouping = {}
        self.note = ""
        self.clear_targets()

    def clear_targets(self):
        self.destination = None
        self.strategy = None
        self.branches = []
        self.mappings = {}
        self.scope = None

    @property
    def area(self):
        return bool(self.destination and not self.destination.get("is_terminal", True))

    @property
    def can_preserve(self):
        return (
            self.area
            and self.method == "source"
            and not self.source["is_terminal"]
            and self.source["space_type"] == self.destination["space_type"]
            and self.source["id"] != self.destination["id"]
        )

    def set_destination(self, row):
        self.clear_targets()
        self.destination = row
        if self.area and not self.can_preserve:
            self.strategy = "available"

    def group(self):
        if self.method == "source":
            return dict(
                mode=self.mode,
                items=[],
                source_id=self.source["id"],
                match=self.match,
                subtree=self.subtree and not self.source["is_terminal"],
            )
        return dict(
            mode=self.mode,
            items=[dict(kind=k, id=i) for k, i in self.selected],
            grouping=self.grouping.copy(),
        )

    def proposal(self):
        data = self.group()
        mappings = [
            {field: row[field] for field in ("kind", "id", "destination_id")}
            for row in self.mappings.values()
        ]
        branches = [dict(source_id=a["id"], destination_id=b["id"]) for a, b in self.branches]
        if self.area:
            if self.strategy:
                data["placement"] = dict(destination_id=self.destination["id"], strategy=self.strategy)
        elif self.destination:
            if self.method == "source":
                branches.append(dict(source_id=self.source["id"], destination_id=self.destination["id"]))
            else:
                mappings = [dict(item, destination_id=self.destination["id"]) for item in data["items"]]
        if self.mode != "move" and self.note.strip():
            data["reason"] = self.note.strip()
        return dict(
            data,
            mappings=mappings,
            branches=branches,
            recommendation_scope=self.scope and self.scope["id"],
            physical_confirmed=False,
        )


def title(number, label):
    with view.action_row().classes("items-center gap-2"):
        ui.label(str(number)).classes(
            "rounded-full w-6 h-6 grid place-items-center bg-blue-50 text-primary font-bold"
        )
        ui.label(t(label)).classes("font-bold text-base")


def tile(field, row, click, *, hint=None):
    style = "border-slate-200 bg-slate-50" if row else "border-dashed border-blue-300"
    with (
        ui.button(on_click=click)
        .props(f"flat no-caps align=start data-bulk-open={field} aria-haspopup=dialog")
        .classes("w-full p-2 border rounded-lg hover:bg-blue-50 " + style)
    ):
        with view.action_row().classes("items-center flex-nowrap gap-3 text-start w-full"):
            if row:
                view.picture(row["space_type"], "48px", occupied=bool(row.get("slot_box")))
            else:
                ui.icon("place", size="26px").classes("rounded-lg bg-blue-50 p-2")
            with ui.column().classes("gap-0 min-w-0 flex-1"):
                if row:
                    ui.label(row["name"]).classes("text-slate-900 font-bold break-words max-w-full").props(
                        "dir=auto"
                    )
                    view.technical(row["address"]).classes("text-sm")
                else:
                    ui.label(t("bulk_pick_target" if field == "destination" else "bulk_" + field)).classes(
                        "font-bold"
                    )
                    if hint:
                        ui.label(t(hint)).classes(view.MUTED)
            ui.icon("edit" if row else "chevron_right", size="18px").classes(
                "" if row else "rtl:-scale-x-100"
            )
            if row:
                ui.label(t("bulk_change")).classes("max-sm:hidden")


def span(rows):
    addresses = list(dict.fromkeys(row["address"] for row in rows))
    return " → ".join((addresses[0], addresses[-1])) if len(addresses) > 1 else addresses[0]


class BulkAssignment:
    def __init__(self, browser, node, revision):
        self.browser = browser
        self.revision = revision
        self.site = node["site_id"]
        roots = browser.pages.get(None, (0, {"items": []}))[1]["items"]
        site = next((row for row in roots if row["id"] == self.site), {})
        self.draft = Assignment({"levels": site.get("levels"), **node})
        self.site_code = node["full_address"].split("/")[0]
        self.subtitle = self.site_code
        root = node if node["space_type"] == "site" else site
        name = (root.get("localized") or root).get("name")
        if name:
            self.subtitle = name + " · " + self.subtitle
        self.physical_only = False
        self.sequence = 0
        self.item_read = None

    def cancel_item_read(self):
        if self.item_read is not None:
            self.item_read.cancel()
            self.item_read = None

    def open(self):
        with ui.dialog() as self.dialog:
            self.panel = ui.card().props("data-bulk-assignment").classes(view.CARD)
            self.main()
        self.dialog.on("hide", self.cancel_item_read)
        self.dialog.on("hide", self.dialog.delete)
        self.dialog.open()

    def active(self):
        return not self.dialog.is_deleted and self.dialog.value and self.browser.current(self.revision)

    def screen(self, caption, *, subtitle=None, art=None, back=None):
        self.sequence += 1
        self.cancel_item_read()
        self.panel.clear()
        with self.panel:
            if caption == "bulk_assignment":
                from .physical_move_views import heading as order_heading

                self.close = order_heading(self.dialog, t(caption), subtitle or self.subtitle)
            else:
                self.close = heading(self.dialog, t(caption), subtitle=subtitle or self.subtitle, artwork=art)
            self.body = ui.column().classes(view.BODY)
            self.feedback = (
                ui.label().props("role=alert").classes("empty:hidden text-negative text-sm px-5 py-1")
            )
            self.progress = ui.linear_progress(show_value=False).props("indeterminate")
            self.progress.set_visibility(False)
            self.footer = view.action_row().classes(view.FOOT)
        if caption != "bulk_assignment":
            with self.footer:
                self.back = ui.button(t("loc_back"), icon="arrow_back", on_click=back or self.main).props(
                    view.FLAT
                )

    async def request(self, path, data, *, params=None, headers=None):
        self.sequence += 1
        token = self.sequence
        self.feedback.set_text("")
        self.progress.set_visibility(True)
        try:
            response = await self.browser.api.request(
                "POST",
                BASE + path,
                json=data,
                params=params,
                headers=headers or {},
                _cancellable_read=headers is None,
            )
        except ApiError as error:
            if token == self.sequence and self.active():
                self.feedback.set_text(self.browser.error_text(error))
            return None
        finally:
            if token == self.sequence and self.active():
                self.progress.set_visibility(False)
        if token == self.sequence and self.active():
            return response
        return None

    async def choose(self, field, value=None, *, terminal=False, unit=None):
        d = self.draft
        items = d.details if d.method == "items" else {}
        loose = any(
            k == "aggregation"
            and i not in d.grouping
            and not any(("box", row[side].get("box_id")) in items for side in ("current", "assigned"))
            for (k, i), row in items.items()
        )
        boxed = any(k == "box" for k, _ in items)
        if unit:
            loose, boxed = unit == "aggregation", unit == "box"
        token = self.sequence
        with self.panel:
            row = await pick_space(
                self.browser,
                self.active,
                t("bulk_" + field),
                (value or {}).get("site_id") or self.site,
                value,
                source=field == "source",
                terminal=terminal,
                site_code=(value or {}).get("address", self.site_code).split("/")[0],
                loose=loose,
                boxed=boxed,
            )
        if self.active() and token == self.sequence:
            return row
        return None

    async def choose_source(self):
        row = await self.choose("source", self.draft.source)
        if row and row["id"] != self.draft.source["id"]:
            await self.change("source", row)

    async def choose_target(self):
        row = await self.choose("destination", self.draft.destination)
        if row:
            self.draft.set_destination(row)
            self.main()

    async def change(self, field, value):
        if getattr(self.draft, field) == value:
            return
        if field == "method" and value == "items":
            return await self.individual()
        setattr(self.draft, field, value)
        self.draft.clear_targets()
        if field == "mode":
            self.draft.note = ""
            self.draft.grouping.clear()
        self.main()

    def placement(self):
        d = self.draft

        def select(strategy):
            d.strategy = strategy
            draw()
            self.review_button.enable()
            self.feedback.set_text("")

        def draw():
            controls.clear()
            with controls:
                if d.can_preserve:
                    choices(STRATEGIES, d.strategy, select)
                else:
                    ui.label(t("bulk_available")).classes("font-semibold")
                ui.label(t("bulk_hint_" + (d.strategy or "strategy"))).classes(view.MUTED)

        controls = ui.column().classes("w-full gap-1").props("data-bulk-strategy")
        draw()

    def main(self):
        d = self.draft
        self.screen("bulk_assignment")
        with self.body:
            title(1, "bulk_mode")
            modes = [m for m in MODES if m[0] != "home" or not self.physical_only]
            choices(modes, d.mode, partial(self.change, "mode"))
            with view.action_row().classes("items-center flex-nowrap gap-2 text-sm text-slate-600"):
                ui.icon("info_outline", color="primary", size="17px")
                ui.label(
                    t(
                        "mo_change_location"
                        if self.physical_only and d.mode == "move"
                        else "bulk_hint_" + d.mode
                    )
                )
            ui.separator()
            with view.action_row().classes(view.LINE + " justify-between"):
                title(2, "bulk_origin")
                choices(
                    [("source", "bulk_source", "account_tree"), ("items", "bulk_individual", "list")],
                    d.method,
                    partial(self.change, "method"),
                    compact=True,
                )
            if d.method == "source":
                tile("source", d.source, self.choose_source)
                with view.action_row().classes(view.LINE + " justify-between"):
                    ui.select(
                        {k: t(v) for k, v in MATCH.items()},
                        label=t("source_matches"),
                        value=d.match,
                        on_change=lambda e: self.change("match", e.value),
                    ).props("outlined dense").classes("w-56 max-w-full")
                    if not d.source["is_terminal"]:
                        ui.checkbox(
                            t("include_descendants"),
                            value=d.subtree,
                            on_change=lambda e: self.change("subtree", e.value),
                        ).props("dense").classes("text-sm")
            else:
                with view.action_row().classes(view.LINE + " justify-between"):
                    ui.button(t("select_items"), icon="playlist_add", on_click=self.individual).props(
                        view.OUTLINE
                    )
                    ui.label(t("bulk_selected") + " · " + str(len(d.selected))).classes("font-bold")
                if d.selected:
                    ui.label(" · ".join(list(d.selected.values())[:SIZE])).classes(view.MUTED).props(
                        "dir=ltr"
                    )
                    if d.grouping:
                        ui.label(t("bulk_links", count=str(len(d.grouping)))).classes("text-primary text-sm")
            ui.separator()
            title(3, "bulk_target")
            can_plan = d.method == "source" or bool(d.selected)
            if d.mappings or d.branches:
                with ui.column().classes(view.GROUP + " bg-slate-50"):
                    with view.action_row().classes(view.LINE + " justify-between"):
                        ui.label(t("bulk_selected")).classes("font-bold")
                        ui.button(t("bulk_reset"), icon="close", on_click=self.reset).props(view.FLAT)
                    if d.mappings:
                        rows = list(d.mappings.values())
                        ui.button(
                            t("bulk_per_item") + " · " + str(len(rows)), icon="list", on_click=self.per_item
                        ).props(view.FLAT)
                        if d.scope:
                            view.technical(span(rows))
                            view.fact(
                                t("capacity_needed"),
                                f"{sum(r['required'] for r in rows)} / {sum({r['destination_id']:r['capacity'] for r in rows}.values())}",
                            )
                    if d.branches:
                        ui.button(
                            t("bulk_branches") + " · " + str(len(d.branches)),
                            icon="account_tree",
                            on_click=self.branch_map,
                        ).props(view.FLAT)
            else:
                tile("destination", d.destination, self.choose_target, hint="bulk_target_hint")
                if d.area:
                    self.placement()
            with view.action_row().classes(view.LINE + " gap-x-2 gap-y-0 justify-between"):
                for caption, icon, callback in (
                    ("recommend_run", "view_week", self.recommend),
                    ("bulk_per_item", "list_alt", self.per_item),
                    ("bulk_branches", "account_tree", self.branch_map),
                ):
                    ui.button(t(caption), icon=icon, on_click=callback).props(view.FLAT).classes(
                        "text-[13px]"
                    ).set_enabled(can_plan)
            if d.mode != "move":
                ui.input(t("bulk_note"), value=d.note, on_change=lambda e: setattr(d, "note", e.value)).props(
                    "outlined dense"
                ).classes("w-full")
        with self.footer:
            ui.button(t("bulk_cancel"), on_click=self.dialog.close).props(view.FLAT)
            ready = d.strategy if d.area else d.destination or d.mappings or d.branches
            self.review_button = ui.button(t("review_move"), icon="fact_check", on_click=self.review).props(
                view.PRIMARY
            )
            self.review_button.set_enabled(bool(can_plan and ready))

    def reset(self):
        self.draft.clear_targets()
        self.main()

    async def individual(self):
        await ItemPicker(self).open()

    async def recommend(self):
        d = self.draft
        scope = d.destination or d.scope or {"id": self.site, "address": self.subtitle}
        self.screen("recommend_run")

        async def change():
            nonlocal scope
            row = await self.choose("area", scope if "name" in scope else None)
            if row:
                scope = row
                await load(0)

        def accept(rows):
            d.clear_targets()
            d.mappings = {key(row): row for row in rows}
            d.scope = scope
            self.main()

        async def load(index):
            label.set_text(scope["address"])
            panel.clear()
            pages.clear()
            data = await self.request(
                f"/nodes/{scope['id']}/recommendations",
                d.group(),
                params={"offset": index * SIZE, "limit": SIZE},
            )
            if data is None:
                return
            with panel:
                if not data["items"]:
                    view.note(t("no_run"), warning=True)
                for run in data["items"]:
                    rows = run["mappings"]
                    with (
                        ui.button(on_click=partial(accept, rows))
                        .props("flat no-caps align=start data-bulk-run")
                        .classes("w-full p-3 rounded-lg border border-slate-200 hover:bg-blue-50") as pick
                    ):
                        pick.props["aria-label"] = span(rows)
                        with view.action_row().classes(view.LINE + " flex-nowrap text-start"):
                            view.picture("slot" if scope.get("child_type") == "slot" else "shelf", "48px")
                            with ui.column().classes("flex-1 gap-1 min-w-0"):
                                view.technical(span(rows)).classes("font-bold text-sm")
                                ui.label(
                                    t("bulk_places", count=str(len({r["destination_id"] for r in rows})))
                                ).classes(view.MUTED)
                            ui.icon("chevron_right").classes("rtl:-scale-x-100")
            with pages:
                pages_bar(index, data["has_more"], load)

        with self.body:
            with view.action_row().classes(view.LINE + " justify-between"):
                label = ui.label().classes("font-semibold").props("dir=auto")
                ui.button(t("bulk_area"), icon="account_tree", on_click=change).props(view.OUTLINE)
            panel = ui.column().classes("w-full gap-2")
        with self.footer:
            pages = view.action_row().classes("gap-1")
        await load(0)

    async def per_item(self):
        d = self.draft
        data = await self.request("/bulk/selection", d.group())
        if data is None:
            return
        if not data["items"]:
            self.feedback.set_text(t("empty_selection"))
            return
        self.screen("map_items")
        rows = data["items"]
        edits = {key(r): d.mappings[key(r)] for r in rows if key(r) in d.mappings}
        if d.destination and not d.area:
            edits = {key(r): target(r, d.destination) for r in rows}

        async def edit(row, index):
            choice = await self.choose("destination", terminal=True, unit=row["kind"])
            if choice:
                edits[key(row)] = target(row, choice)
                draw(index)

        def draw(index):
            listing.clear()
            with listing:
                ui.label(t("bulk_selected") + f" · {len(edits)} / {len(rows)}").classes("font-semibold")
                for row in rows[index * SIZE : (index + 1) * SIZE]:
                    with ui.column().classes(view.GROUP):
                        with view.action_row().classes(view.LINE + " justify-between"):
                            view.technical(row["code"]).classes("font-bold")
                            ui.button(
                                t("bulk_change" if key(row) in edits else "bulk_pick_target"),
                                icon="place",
                                on_click=partial(edit, row, index),
                            ).props(view.FLAT)
                        for side in ("current", "assigned"):
                            address = row.get(side + "_address")
                            if address:
                                view.fact(view.caption(side), display_location(address), code=True)
                        if key(row) in edits:
                            view.fact(t("bulk_target"), edits[key(row)]["address"], code=True)
                pages_bar(index, (index + 1) * SIZE < len(rows), draw)
            use.set_enabled(len(edits) == len(rows))

        def accept():
            if edits != d.mappings:
                d.mappings, d.scope, d.destination, d.strategy = edits, None, None, None
            self.main()

        with self.body:
            listing = ui.column().classes("w-full gap-2")
        with self.footer:
            use = ui.button(t("bulk_accept"), icon="check", on_click=accept).props(view.PRIMARY)
        draw(0)

    def branch_map(self):
        d = self.draft
        self.screen("branch_mapping")
        rules = d.branches.copy()
        pair = {"source": d.source if d.method == "source" else None, "destination": d.destination}

        async def edit(field):
            row = await self.choose(field, pair[field])
            if row:
                pair[field] = row
                draw()

        def add():
            rule = pair["source"], pair["destination"]
            if rule not in rules:
                rules.append(rule)
            pair.update(source=None, destination=None)
            draw()

        def remove(index):
            rules.pop(index)
            draw()

        def accept():
            if rules != d.branches:
                d.branches, d.destination, d.strategy = rules, None, None
            self.main()

        def draw():
            self.body.clear()
            with self.body:
                view.note(t("bulk_rule_hint"))
                for field, row in pair.items():
                    ui.label(t("bulk_" + field)).classes("font-semibold")
                    tile(field, row, partial(edit, field))
                ui.button(t("add_mapping"), icon="add", on_click=add).props(view.OUTLINE).set_enabled(
                    all(pair.values())
                )
                for i, (a, b) in enumerate(rules):
                    with view.action_row().classes(view.LINE + " flex-nowrap"):
                        view.technical(a["address"] + " → " + b["address"]).classes("flex-1 text-sm min-w-0")
                        ui.button(icon="close", on_click=partial(remove, i)).props(
                            "flat dense round"
                        ).tooltip(t("delete"))
            use.set_enabled(bool(rules or d.branches))

        with self.footer:
            use = ui.button(t("bulk_accept"), icon="check", on_click=accept).props(view.PRIMARY)
        draw()

    async def review(self):
        proposal = self.draft.proposal()
        result = await self.request("/bulk/preview", proposal)
        if not result or proposal != self.draft.proposal():
            return
        mode = next(label for code, label, _ in MODES if code == proposal["mode"])
        with self.panel:
            subtitle = t(mode) + " · " + self.subtitle
        self.screen("review_move", subtitle=subtitle)
        MovementReview(self, result, proposal)
        if proposal["mode"] != "home":
            from .physical_moves import release_controls

            release_controls(self, proposal, result)
            return
        retry = {"Idempotency-Key": str(uuid4())}

        async def confirm():
            if not save.enabled or not self.active() or not self.footer.visible or save.is_deleted:
                return
            save.disable()
            self.body.props("inert")
            self.back.disable()
            self.close.disable()
            self.dialog.props("persistent")
            receipt = await self.request(
                "/bulk/confirm",
                dict(
                    proposal,
                    review_token=result["review_token"],
                    physical_confirmed=False,
                ),
                headers=retry,
            )
            if not receipt:
                if self.active() and not save.is_deleted:
                    self.body.props(remove="inert")
                    self.dialog.props(remove="persistent")
                    self.close.enable()
                    self.back.enable()
                    save.enable()
                return
            self.dialog.close()
            ui.notify(t("bulk_saved") + " · " + str(receipt["count"]))
            await self.browser.details("holdings")

        with self.footer:
            save = ui.button(t("confirm_assignment"), icon="check", on_click=confirm).props(
                view.PRIMARY + " data-review-confirm"
            )
