"""Organize one authorized movement preview. Use the IDs from the preview for all associations."""

from dataclasses import dataclass, field

CLAIMS = ("occupied", "reserved", "available")
SIDES = {"move": ("current",), "home": ("assigned",), "relocate": ("current", "assigned")}


@dataclass
class ReviewRow:
    item: dict
    members: list[dict] = field(default_factory=list)

    @property
    def box(self):
        return self.item["kind"] == "box"

    def locations(self, stage, sides):
        for item in (self.item, *self.members):
            for side in sides:
                values = item[stage]
                identity = values.get("effective_" + side + "_space_id", values.get(side + "_space_id"))
                if identity and identity > 0:
                    yield identity


def group_items(items, side):
    """A reservation in another box must not change the membership of a physical move."""
    boxes = {item["id"]: ReviewRow(item) for item in items if item["kind"] == "box"}
    separate = []
    for item in items:
        if item["kind"] == "aggregation":
            carrier = boxes.get(item["after"].get(side + "_box_id"))
            if carrier is None:
                separate.append(ReviewRow(item))
            else:
                carrier.members.append(item)
    return [*boxes.values(), *separate]


def totals(spaces):
    """Do not infer a restricted measure or count unknown capacity as zero."""
    result = {}
    for stage in ("before", "after"):
        result[stage] = {}
        for claim in CLAIMS:
            values = [space[stage].get(claim) for space in spaces]
            result[stage][claim] = None if None in values else sum(values)
    return result


def shared_path(addresses):
    """Keep only complete codes that are common to the addresses."""
    parts = []
    for column in zip(*(address.split("/") for address in addresses)):
        if not column[0] or len(set(column)) != 1:
            break
        parts.append(column[0])
    return "/".join(parts)


class MovementPlan:
    def __init__(self, result, terminals):
        self.mode = result["mode"]
        self.sides = SIDES[self.mode]
        self.side = self.sides[0]
        self.rows = group_items(result["items"], self.side)
        self.boxes = sum(row.box for row in self.rows)
        self.aggregations = len(result["items"]) - self.boxes
        self.only_boxes = self.boxes == len(self.rows)
        self.spaces = {space["before"]["id"]: space for space in result["spaces"]}
        self.sources = {key for row in self.rows for key in row.locations("before", self.sides)}
        self.targets = {key for row in self.rows for key in row.locations("after", self.sides)}
        sites = {space["address"].split("/")[0] for space in self.spaces.values()}
        levels = {terminals.get(site) for site in sites}
        self.slots = levels == {"slot"}
        self.comparable = len(sites) == 1 or (None not in levels and len(levels) == 1)
        self.parents = self.common_parents()

    def related(self, row):
        keys = dict.fromkeys(key for stage in ("before", "after") for key in row.locations(stage, self.sides))
        return [self.spaces[key] for key in keys if key in self.spaces]

    def common_parents(self):
        """Shorten a route only if the banner can show both complete parent addresses."""
        parents = {}
        for stage in ("before", "after"):
            addresses = {row.item[stage].get(self.side + "_address") or "" for row in self.rows}
            paths = {address.rpartition("/")[0] for address in addresses}
            path = shared_path(paths)
            if not path or (len(paths) > 1 and "/" not in path):
                return {}
            parents[stage] = path
        return parents

    def route_label(self, row, stage):
        address = row.item[stage].get(self.side + "_address")
        if not self.parents:
            return address
        parent = self.parents[stage]
        suffix = address.removeprefix(parent + "/")
        if "/" in suffix:
            return suffix
        other = self.parents["after" if stage == "before" else "before"].split("/")
        codes = parent.split("/")
        first = next((code for i, code in enumerate(codes) if i >= len(other) or code != other[i]), codes[-1])
        return first + " / " + suffix

    def summary(self):
        # An exchange can use the same space on both sides. Show each such space once.
        if not self.comparable or self.sources & self.targets or self.sources | self.targets != self.spaces.keys():
            return {}
        result = {}
        for label, keys in (("source", self.sources), ("destination", self.targets)):
            if keys:
                spaces = [self.spaces[key] for key in keys]
                result[label] = dict(totals(spaces), address=shared_path(s["address"] for s in spaces))
        return result

    def retained_reservations(self):
        if not (self.slots and self.mode == "move" and self.sources and self.targets):
            return False

        def matches(keys, before, after):
            return all(
                tuple(self.spaces[key][stage].get(claim) for claim in CLAIMS) == values
                for key in keys for stage, values in (("before", before), ("after", after))
            )
        return (self.sources | self.targets == self.spaces.keys()
                and matches(self.sources, (1, 1, 0), (0, 1, 0))
                and matches(self.targets, (0, 0, 1), (1, 0, 0)))
