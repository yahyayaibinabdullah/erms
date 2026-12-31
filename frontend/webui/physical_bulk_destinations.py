"""Plan exact destinations. Keep edits private until the worker accepts them."""

from functools import partial

from nicegui import ui

from . import physical_location_views as view
from .physical_box_directory import box_count
from .physical_bulk_picker import pages_bar
from .physical_bulk_review import FRAME
from .physical_location_controls import display_location
from .physical_move_views import art
from .physical_space_grid import page_controls
from .physical_space_messages import space_text as t

SIZE = 5
LINE = view.LINE + " justify-between"
ROW = (
    "w-full gap-2 grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] "
    "sm:grid-cols-[1.1fr_1.25fr_1.25fr_6rem] items-center px-3 py-2"
)
BLUE = "text-[#0966a6] bg-blue-50"


def key(row):
    return row["kind"], row["id"]


def target(row, destination):
    return dict(
        kind=row["kind"],
        id=row["id"],
        destination_id=destination["id"],
        address=destination["address"],
        code=row["code"],
        space_type=destination.get("space_type"),
    )


def source_address(row, match):
    return display_location(row.get("assigned_address" if match == "assigned" else "current_address"))


def address_label(address, prefix):
    short = address[len(prefix) + 1 :] if prefix and address.startswith(prefix + "/") else address
    label = view.technical(short)
    label.props["aria-label"] = address
    if address != short:
        label.tooltip(address)
    return label


def count_label(rows):
    if all(row["kind"] == "box" for row in rows):
        return box_count(len(rows))
    return t("mo_unit") + " · " + str(len(rows))


def pill(text, complete=False):
    ui.label(text).props("role=status").classes(
        "rounded-full px-2.5 py-1 text-xs font-semibold " + ("text-teal-800 bg-teal-50" if complete else BLUE)
    )


def unit(row, number=None):
    with view.action_row().classes("gap-1 items-center flex-nowrap min-w-0 max-sm:col-span-full"):
        if number:
            pill(str(number))
        art("box" if row["kind"] == "box" else "folder", "34px")
        view.technical(row["code"]).classes("font-bold text-[13px]")


def show_list(rows, match, proposed=None):
    with ui.dialog() as dialog, ui.card().classes(view.CARD):
        from .physical_bulk_picker import heading

        heading(dialog, count_label(rows), subtitle=t("bulk_selected_items"))
        listing = ui.column().classes(view.BODY)
        with view.action_row().classes(view.FOOT):
            ui.button(t("loc_back"), icon="arrow_back", on_click=dialog.close).props(view.FLAT)

        def render(page):
            listing.clear()
            with listing:
                with ui.column().classes(FRAME):
                    for i, row in enumerate(rows[page * SIZE : (page + 1) * SIZE], page * SIZE + 1):
                        with ui.grid().classes(ROW + " border-b border-slate-100"):
                            unit(row, i)
                            view.technical(source_address(row, match)).classes("text-xs min-w-0")
                            if proposed and key(row) in proposed:
                                view.technical(proposed[key(row)]["address"]).classes(
                                    "text-xs min-w-0 text-primary"
                                )
                page_controls(page, len(rows), render, SIZE)

        render(0)
    dialog.on("hide", dialog.delete)
    dialog.open()


def route(draft, rows, area, proposed=None):
    with view.action_row().classes(LINE):
        with view.action_row().classes("items-center gap-2"):
            name = draft.source["name"] if draft.method == "source" else t("bulk_selected_items")
            ui.label(name).props("dir=auto").classes("font-bold break-all")
            if area:
                ui.icon("arrow_forward", color="primary", size="16px").classes("rtl:-scale-x-100")
                ui.label(area.get("name") or area["address"]).props("dir=auto").classes("font-bold break-all")
            pill(count_label(rows))
        label = "mo_range_boxes" if all(r["kind"] == "box" for r in rows) else "mo_range_items"
        ui.button(
            t(label), icon="inventory_2", on_click=partial(show_list, rows, draft.match, proposed)
        ).props(view.FLAT + " data-view-carriers")


def slot_frame(cells, mappings):
    """Keep the storage order. Split long shelves into groups of ten."""
    if not cells:
        return
    numbers = {r["destination_id"]: (n, r["code"]) for n, r in enumerate(mappings, 1)}
    visible = {r["id"] for r in cells}
    cells = cells + [
        dict(id=r["destination_id"], address=r["address"], state="available")
        for r in mappings
        if r["destination_id"] not in visible
    ]
    groups = []
    for cell in cells:
        parent = cell["address"].rpartition("/")[0]
        if not groups or groups[-1][0] != parent or len(groups[-1][1]) == 10:
            groups.append((parent, []))
        groups[-1][1].append(cell)
    with ui.column().classes(
        "w-full gap-1 bg-slate-50 border border-blue-100 rounded-lg px-2.5 py-2 shrink-0"
    ):
        with ui.column().props("data-range-map").classes("w-full max-h-44 overflow-y-auto gap-1 flex-nowrap"):
            last = None
            for parent, group in groups:
                prefix, _, shelf = parent.rpartition("/")
                if prefix and prefix != last:
                    view.technical(prefix).classes("text-xs font-bold")
                last = prefix
                with ui.grid(columns="minmax(48px,auto) repeat(10,minmax(0,1fr))").classes(
                    "w-full min-w-[470px] items-end gap-1 shrink-0"
                ):
                    view.technical(shelf).classes("text-xs font-bold pb-1")
                    for cell in group:
                        picked = numbers.get(cell["id"])
                        state = "mo_range_offer" if picked else cell["state"]
                        style = {
                            "mo_range_offer": "bg-[#1083d2] text-white border-blue-500",
                            "occupied": "bg-slate-500 text-white border-slate-500",
                            "available": "bg-white border-blue-200",
                            "reserved": "bg-amber-100 text-amber-800 border-amber-400",
                        }
                        with ui.column().classes("items-center gap-0 min-w-0"):
                            view.technical(cell["address"].split("/")[-1]).classes(
                                "text-[11px] text-slate-600"
                            )
                            with ui.element("div").classes(
                                "w-full rounded border border-b-[3px] h-6 grid place-items-center "
                                + style.get(state, "bg-slate-200 text-slate-700")
                            ) as tile:
                                tile.props["aria-label"] = (
                                    cell["address"] + " · " + (picked[1] if picked else t(state))
                                )
                                tile.tooltip(tile.props["aria-label"])
                                if picked:
                                    ui.label(str(picked[0])).classes("font-bold text-xs")
                                elif state != "available":
                                    ui.icon("inventory_2" if state == "occupied" else "lock", size="15px")
        with view.action_row().classes("items-center justify-center w-full gap-x-3 gap-y-1"):
            for name, color in (
                ("mo_range_offer", "bg-[#1083d2]"),
                ("mo_range_free", "bg-white border border-blue-300"),
                ("occupied", "bg-slate-500"),
                ("reserved", "bg-amber-100 border border-amber-400"),
            ):
                with view.action_row().classes("items-center gap-1 text-xs text-slate-600"):
                    ui.element("span").classes("w-3 h-3 rounded-sm " + color)
                    ui.label(t(name))


def ordered_span(run):
    addresses = {r["destination_id"]: r["address"] for r in run["mappings"]}
    start, end = (addresses[run["ordered"][i]] for i in (0, -1))
    if start == end:
        return start
    parent = start.rpartition("/")[0]
    return start + " – " + (end.split("/")[-1] if end.rpartition("/")[0] == parent else end)


class Destinations:
    def __init__(self, form, rows):
        self.form = form
        self.d = form.draft
        self.rows = rows
        self.area = self.d.destination or self.d.scope or self.d.context
        self.boxes = all(r["kind"] == "box" for r in rows)
        self.edits = {key(r): self.d.mappings[key(r)] for r in rows if key(r) in self.d.mappings}
        self.rules = {a["id"]: (a, b) for a, b in self.d.branches}
        self.level = None
        self.groups = {}
        self.browse = None
        self.page = 0

    def save(self):
        d = self.d
        if d.scope and not self.rules and self.edits == d.mappings:
            self.form.main()
            return
        d.clear_targets()
        d.context, d.mappings = self.area, self.edits.copy()
        d.branches = list(self.rules.values())
        d.mapped_only = bool(self.rules)
        self.form.main()

    async def ranges(self):
        form, d = self.form, self.d
        self.area = self.area or form.site_area
        form.screen("recommend_run")
        with form.body:
            panel = ui.column().classes("w-full gap-2.5")
        with form.footer:
            use = ui.button(t("mo_range_use"), icon="check", on_click=lambda: accept()).props(
                view.PRIMARY + " data-range-accept"
            )
        selected = None

        def accept():
            if not selected:
                return
            d.clear_targets()
            d.scope = self.area
            d.mappings = {key(r): r for r in selected["mappings"]}
            d.layout = data["layout"]
            d.range_label = ordered_span(selected)
            form.main()

        def gaps():
            d.set_destination(dict(self.area, is_terminal=False))
            d.strategy = "available"
            form.main()

        async def change():
            row = await form.choose("area", self.area if self.area.get("name") else None)
            if row:
                self.area = row
                await load(0)

        def draw(index, choice):
            nonlocal selected
            panel.clear()
            selected = choice
            use.set_enabled(bool(choice))
            with panel:
                records = choice["mappings"] if choice else []
                by_key = {key(r): r for r in records}
                route(d, self.rows, self.area, by_key)
                if choice:
                    slot_frame(data["layout"], records)
                with view.action_row().classes(LINE):
                    ui.label(t("mo_range_choose")).classes("font-semibold text-sm")
                    ui.button(t("bulk_area"), icon="account_tree", on_click=change).props(view.OUTLINE)
                if not choice:
                    view.note(
                        t("mo_range_missing" if not self.area.get("is_terminal", False) else "no_run"),
                        warning=True,
                    )
                    if not self.area.get("is_terminal", False):
                        ui.button(t("bulk_available"), icon="auto_awesome", on_click=gaps).props(view.OUTLINE)
                    if index:
                        pages_bar(index, False, load)
                    return
                with ui.column().classes(FRAME):
                    for run in data["items"]:
                        active = run == choice
                        with ui.button(color=None, on_click=partial(draw, index, run)).props(
                            f"flat no-caps data-bulk-run aria-pressed={str(active).lower()}"
                        ).classes(
                            "w-full px-3 py-1.5 rounded-none border-b border-blue-100 "
                            + (BLUE if active else "text-slate-800")
                        ) as button:
                            button.props["aria-label"] = ordered_span(run)
                            with view.action_row().classes(view.LINE + " flex-nowrap text-start"):
                                ui.icon(
                                    "radio_button_checked" if active else "radio_button_unchecked",
                                    color="primary",
                                    size="17px",
                                )
                                view.technical(ordered_span(run)).classes(
                                    "flex-1 min-w-0 text-[13px] font-semibold"
                                )
                                if active:
                                    ui.icon("check", color="primary", size="16px")
                                ui.label(t("bulk_places", count=str(len(set(run["ordered"]))))).classes(
                                    "text-xs"
                                )
                pages_bar(index, data["has_more"], load)

        async def load(index):
            nonlocal data, selected
            selected = None
            use.disable()
            panel.clear()
            data = await form.request(
                f"/nodes/{self.area['id']}/recommendations",
                d.group(),
                params=dict(offset=index * SIZE, limit=SIZE, layout=True),
            )
            if data is None:
                if form.active() and not panel.is_deleted:
                    with panel:
                        ui.button(t("bulk_area"), icon="account_tree", on_click=change).props(view.OUTLINE)
                return
            choice = next(iter(data["items"]), None)
            if choice and {key(r) for r in choice["mappings"]} != {key(r) for r in self.rows}:
                form.feedback.set_text(t("mo_branch_missing"))
                return
            draw(index, choice)

        data = None
        await load(0)

    def constraint(self, row):
        for node in row.get("branch", []):
            if node["id"] in self.rules:
                return self.rules[node["id"]][1]
        return None

    def per_item(self, mapped=False):
        form, d = self.form, self.d
        if not mapped and self.rules:
            mapped = all(self.constraint(r) for r in self.rows)
            if not mapped:
                return self.branches()
        if (
            d.destination
            and not d.area
            and not self.rules
            and (d.destination["space_type"] != "slot" or len(self.rows) == 1)
        ):
            self.edits = {key(r): target(r, d.destination) for r in self.rows}
        form.screen("bulk_per_item", back=self.branches if mapped else form.main)
        with form.body:
            route(d, self.rows, self.area, self.edits)
            panel = ui.column().classes("w-full gap-2")
        with form.footer:
            use = ui.button(t("mo_item_use"), icon="check", on_click=self.save).props(
                view.PRIMARY + " data-use-destinations"
            )

        async def edit(row, page):
            old = self.edits.get(key(row))
            root = self.constraint(row)
            start = root or self.browse or self.area
            if old:
                start = dict(
                    id=old["destination_id"],
                    address=old["address"],
                    terminal=old.get("space_type") or ("slot" if d.layout else None),
                )
            taken = {
                entry["destination_id"]: entry["code"] for k, entry in self.edits.items() if k != key(row)
            }
            choice = await form.choose(
                "destination", start, terminal=True, unit=row["kind"], carrier=row, taken=taken, branch=root
            )
            if choice:
                self.edits[key(row)] = target(row, choice)
                self.browse = (
                    dict(id=choice["parent_id"], address=choice["address"], site_id=choice["site_id"])
                    if choice.get("parent_id")
                    else None
                )
                draw(page)

        def draw(index):
            panel.clear()
            complete = len(self.edits) == len(self.rows)
            use.set_enabled(complete)
            source = d.source if d.method == "source" and d.match != "both" else None

            def scope(node, addresses):
                if not node or len(self.rows) < 2:
                    return None
                root = node["address"]
                if not addresses or not all(a and a.startswith(root + "/") for a in addresses):
                    return None
                parents = {a.rpartition("/")[0].rpartition("/")[0] for a in addresses}
                if len(parents) == 1:
                    shared = next(iter(parents))
                    if shared.startswith(root + "/"):
                        return shared
                return root

            with panel:
                before = scope(source, [source_address(r, d.match) for r in self.rows])
            after = scope(self.area, [r["address"] for r in self.edits.values()])
            with panel:
                with view.action_row().classes(LINE):
                    ui.label(
                        t(
                            "mo_slot_hint"
                            if self.boxes
                            and (
                                (mapped and all(b.get("terminal") == "slot" for a, b in self.rules.values()))
                                or (not mapped and (self.area or {}).get("terminal") == "slot")
                            )
                            else "mo_item_hint"
                        )
                    ).classes("font-semibold")
                    pill(t("mo_item_set") + f" · {len(self.edits)} / {len(self.rows)}", complete)
                with ui.column().classes(FRAME).props("data-item-plan"):
                    with ui.grid().classes(
                        ROW + " max-sm:hidden bg-[#ebf6ff] text-[#074d78] text-xs font-bold"
                    ):
                        ui.label(t("holdings_box" if self.boxes else "bulk_content"))
                        ui.label(source["name"] if before else t("bulk_review_from")).props("dir=auto")
                        ui.label(
                            self.area.get("name") or self.area["address"] if after else t("bulk_review_to")
                        ).props("dir=auto")
                    for row in self.rows[SIZE * index : SIZE * (index + 1)]:
                        with ui.grid().classes(ROW + " border-t border-slate-200").props("data-item-target"):
                            unit(row)
                            with ui.column().classes("gap-0.5 min-w-0 text-xs"):
                                address_label(source_address(row, d.match), before)
                                if d.match == "both" and row["current_address"] != row["assigned_address"]:
                                    view.technical(display_location(row["assigned_address"])).classes(
                                        "text-slate-500"
                                    )
                            entry = self.edits.get(key(row))
                            if entry:
                                address_label(entry["address"], after).classes(
                                    "min-w-0 text-xs text-[#0966a6] font-semibold"
                                )
                            elif root := self.constraint(row):
                                view.technical(root["address"]).classes("min-w-0 text-xs text-slate-600")
                            else:
                                ui.label(t("mo_item_unset")).classes("text-xs text-slate-600")
                            button = ui.button(
                                t("bulk_change" if entry else "mo_item_choose"),
                                on_click=partial(edit, row, index),
                            ).props((view.FLAT if entry else view.OUTLINE) + " data-item-choose")
                            button.props["aria-label"] = (
                                t("bulk_change" if entry else "mo_item_choose") + " · " + row["code"]
                            )
                page_controls(index, len(self.rows), draw, SIZE)
                if (
                    mapped
                    and complete
                    and self.boxes
                    and all(r.get("space_type") == "slot" for r in self.edits.values())
                ):
                    view.note(t("mo_branch_done"))

        draw(0)

    def branches(self):
        form, d = self.form, self.d
        form.screen("bulk_branches")
        paths = [r.get("branch", []) for r in self.rows]
        common = [
            n["space_type"]
            for n in paths[0]
            if all(any(m["space_type"] == n["space_type"] for m in path) for path in paths)
        ]
        with form.body:
            route(d, self.rows, self.area, self.edits)
            if not common:
                self.rules.clear()
                view.note(t("mo_branch_absent"), warning=True)
                with form.footer:
                    ui.button(t("bulk_per_item"), on_click=self.per_item).props(view.OUTLINE)
                return
            if self.level is None:
                saved = next(iter(self.rules.values()), (None, None))[0]
                self.level = (
                    saved["space_type"]
                    if saved and saved["space_type"] in common
                    else (common[-2] if common[-1] == "slot" and len(common) > 1 else common[-1])
                )
                if saved and self.level != saved["space_type"]:
                    self.rules.clear()
                    self.edits.clear()
            info = ui.label(t("mo_branch_info")).classes(
                "w-full rounded-lg p-2.5 bg-sky-50 text-slate-700 text-sm"
            )
            panel = ui.column().classes("w-full gap-2")

        def regroup():
            self.groups = {}
            for row in self.rows:
                node = next(n for n in row["branch"] if n["space_type"] == self.level)
                self.groups.setdefault(node["id"], (node, []))[1].append(row)
            self.rules = {k: v for k, v in self.rules.items() if k in self.groups}
            self.edits = {
                key(r): self.edits[key(r)] for r in self.rows if self.constraint(r) and key(r) in self.edits
            }

        def change_level(event):
            if event.value and event.value != self.level:
                self.level = event.value
                self.rules.clear()
                self.edits.clear()
                regroup()
                draw(0)

        def revise(node, items, dest=None):
            if dest and self.rules.get(node["id"], (None, {}))[1].get("id") == dest["id"]:
                return
            self.rules.pop(node["id"], None)
            if dest:
                self.rules[node["id"]] = (node, dest)
            for row in items:
                self.edits.pop(key(row), None)
                if dest and dest["is_terminal"] and (dest["space_type"] != "slot" or len(items) == 1):
                    self.edits[key(row)] = target(row, dest)
            form.feedback.set_text("")
            draw(self.page)

        async def edit(node, items):
            current = self.rules.get(node["id"], (None, None))[1]
            chosen = await form.choose(
                "destination", current or self.area, branch_source=node, carriers=items
            )
            if chosen:
                revise(node, items, chosen)

        async def allocate():
            branches = [dict(source_id=a["id"], destination_id=b["id"]) for a, b in self.rules.values()]
            fixed = [{k: r[k] for k in ("kind", "id", "destination_id")} for r in self.edits.values()]
            response = await form.request(
                "/bulk/branch-allocations", dict(d.group(), branches=branches, mappings=fixed)
            )
            if response is None:
                return
            if branches != [dict(source_id=a["id"], destination_id=b["id"]) for a, b in self.rules.values()]:
                return
            assigned = {key(r): dict(r, space_type="slot") for r in response["mappings"]}
            if assigned.keys() != {key(r) for r in self.rows}:
                form.feedback.set_text(t("mo_branch_missing"))
                return
            self.edits = assigned
            self.per_item(True)

        with form.footer:
            with view.action_row().classes("items-center gap-2"):
                manual = ui.button(
                    t("bulk_per_item"), icon="list_alt", on_click=partial(self.per_item, True)
                ).props(view.OUTLINE + " data-branches-manual")
                auto = ui.button(t("mo_branch_automatic"), icon="auto_awesome", on_click=allocate).props(
                    view.PRIMARY + " data-branches-auto"
                )

        def location(node):
            with view.action_row().classes("min-w-0 gap-1.5 items-center flex-nowrap"):
                view.picture(node["space_type"], "46px", occupied=True)
                with ui.column().classes("min-w-0 gap-0"):
                    ui.label(node["name"]).props("dir=auto").classes("font-semibold break-words")
                    view.technical(node["address"]).classes("text-xs text-slate-600")

        def draw(page):
            panel.clear()
            self.page = page
            ready = len(self.rules) == len(self.groups)
            auto_ok = self.boxes and all(
                b.get("terminal", "slot") == "slot" and (not b["is_terminal"] or b["space_type"] == "slot")
                for a, b in self.rules.values()
            )
            auto.set_visibility(auto_ok)
            with panel:
                manual.set_text(t("mo_branch_edit" if auto_ok and self.edits else "bulk_per_item"))
            auto.set_enabled(ready)
            manual.set_enabled(ready)
            with panel:
                info.set_text(t("mo_branch_info" if auto_ok else "mo_branch_manual"))
            total = sum(len(items) for node, items in self.groups.values() if node["id"] in self.rules)
            with panel:
                with view.action_row().classes(LINE):
                    ui.select(
                        {v: t(v) for v in common},
                        label=t("mo_branch_select"),
                        value=self.level,
                        on_change=change_level,
                    ).classes("w-44").props("outlined dense options-dense data-branch-level")
                    pill(t("mo_branch_count") + f" · {total} / {len(self.rows)}", ready)
                with ui.column().classes(FRAME):
                    for node, items in list(self.groups.values())[page * SIZE : (page + 1) * SIZE]:
                        dest = self.rules.get(node["id"], (None, None))[1]
                        with ui.column().props("data-branch-pair").classes(
                            "w-full gap-1 px-3 py-2 border-b border-blue-100"
                        ):
                            with ui.grid(columns="minmax(0,1fr) auto minmax(0,1fr)").classes(
                                "w-full items-center gap-2"
                            ):
                                location(node)
                                ui.icon("arrow_forward", size="18px", color="primary").classes(
                                    "rtl:-scale-x-100"
                                )
                                if dest:
                                    location(dest)
                                else:
                                    ui.button(
                                        t("mo_branch_shelf" if self.level == "shelf" else "mo_branch_map"),
                                        icon="add",
                                        on_click=partial(edit, node, items),
                                    ).props(view.OUTLINE + " data-map-branch").classes("justify-self-start")
                            with view.action_row().classes(view.LINE):
                                pill(count_label(items))
                                if dest:
                                    count = sum(key(r) in self.edits for r in items)
                                    ui.label(t("mo_item_set") + f" · {count} / {len(items)}").classes(
                                        "text-xs text-slate-600"
                                    )
                                    ui.space()
                                    ui.button(
                                        t("bulk_change"), icon="edit", on_click=partial(edit, node, items)
                                    ).props(view.FLAT + " data-change-branch").tooltip(t("mo_branch_change"))
                                    remove = ui.button(
                                        icon="delete_outline", on_click=partial(revise, node, items)
                                    ).props("flat dense round data-remove-branch")
                                    remove.props["aria-label"] = t("bulk_remove", code=node["code"])
                                else:
                                    ui.label(t("mo_branch_unset")).classes(
                                        "text-xs font-semibold text-amber-800"
                                    )
                page_controls(page, len(self.groups), draw, SIZE)

        regroup()
        draw(min(self.page, (len(self.groups) - 1) // SIZE))
