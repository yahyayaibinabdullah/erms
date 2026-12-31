"""Check the associations and capacity figures in one complete bulk preview."""

import pytest

from frontend.webui.physical_bulk_plan import MovementPlan, group_items


def box(number, src, dst):
    def position(key):
        return dict(current_space_id=key, current_address=f"S/A/L{key}",
                    assigned_space_id=src, assigned_address=f"S/A/L{src}")
    return dict(kind="box", id=number, code=f"BX{number}", before=position(src), after=position(dst))


def member(number, current, home):
    return dict(kind="aggregation", id=number, code=f"AG{number}",
                before=dict(current_box_id=home, assigned_box_id=home),
                after=dict(current_box_id=current, assigned_box_id=home))


def location(key, before, after):
    def measures(data):
        return dict(id=key, occupied=data[0], reserved=data[1], available=data[2])
    return dict(address=f"S/A/L{key}", before=measures(before), after=measures(after))


@pytest.mark.parametrize("count", [1, 2, 10, 20])
def test_four_aggregations_per_box_are_counted_once(count):
    boxes = [box(i, i, i + count) for i in range(1, count + 1)]
    members = [member(4 * i + n, i, i) for i in range(1, count + 1) for n in range(4)]
    spaces = [location(i, (1, 1, 0), (0, 1, 0)) for i in range(1, count + 1)]
    spaces += [location(i + count, (0, 0, 1), (1, 0, 0)) for i in range(1, count + 1)]
    plan = MovementPlan(dict(items=members + boxes, mode="move", spaces=spaces), {"S": "slot"})
    assert (len(plan.rows), plan.boxes, plan.aggregations) == (count, count, count * 4)
    assert all(len(row.members) == 4 for row in plan.rows)
    assert plan.related(plan.rows[-1]) == [spaces[count - 1], spaces[-1]]
    assert plan.summary()["source"]["after"] == dict(occupied=0, reserved=count, available=0)
    assert plan.summary()["destination"]["before"]["available"] == count
    assert plan.retained_reservations()


def test_use_proposed_membership_for_the_operation_and_keep_loose_aggregations():
    moved = member(1, 2, 1)
    loose = member(2, None, None)
    outside = member(3, 77, 77)
    items = [moved, box(1, 3, 4), loose, box(2, 6, 5), outside]
    current = group_items(items, "current")
    assigned = group_items(items, "assigned")
    assert [r.members for r in current] == [[], [moved], [], []]
    assert [r.members for r in assigned] == [[moved], [], [], []]
    assert [r.item for r in current[2:]] == [loose, outside]


def test_shared_destination_unknown_measures_and_different_branches():
    spaces = [location(i, (1, 0, 2), (0, 0, 3)) for i in (1, 2)]
    spaces.append(location(3, (None, None, None), (None, None, None)))
    boxes = [box(1, 1, 3), box(2, 2, 3)]
    boxes[1]["before"]["current_address"] = "S/B/L2"
    plan = MovementPlan(dict(items=boxes, spaces=spaces, mode="move"), {"S": "shelf"})
    assert not plan.parents and not plan.slots and not plan.retained_reservations()
    assert plan.summary()["source"]["after"]["available"] == 6
    assert plan.summary()["destination"]["after"]["available"] is None
    assert len(plan.related(plan.rows[1])) == 2
    assert len(plan.spaces) == 3
    assert plan.summary()["destination"]["address"] == "S/A/L3"


def test_preserve_different_shelves_when_abbreviating_a_recommended_route():
    boxes = [box(1, 1, 3), box(2, 2, 4)]
    for index, item in enumerate(boxes, 1):
        item["before"]["current_address"] = f"S/R1/A/L{index}"
        item["after"]["current_address"] = f"S/R2/SH{index}/L1"
    plan = MovementPlan(dict(items=boxes, spaces=[], mode="move"), {"S": "slot"})
    assert plan.parents == {"before": "S/R1/A", "after": "S/R2"}
    assert [plan.route_label(r, "before") for r in plan.rows] == ["R1 / L1", "R1 / L2"]
    assert [plan.route_label(r, "after") for r in plan.rows] == ["SH1/L1", "SH2/L1"]
    boxes[0]["before"]["current_address"] = None
    unplaced = MovementPlan(dict(items=boxes, spaces=[], mode="move"), {"S": "slot"})
    assert not unplaced.parents
    assert unplaced.route_label(unplaced.rows[0], "after") == "S/R2/SH1/L1"


def test_do_not_combine_different_capacity_units_or_count_a_missing_space():
    spaces = [location(1, (1, 1, 0), (0, 1, 0)), location(2, (0, 0, 4), (1, 0, 3))]
    spaces[1]["address"] = "OTHER/SH2"
    data = dict(items=[box(1, 1, 2)], spaces=spaces, mode="move")
    plan = MovementPlan(data, {"S": "slot", "OTHER": "shelf"})
    assert not plan.summary() and not plan.retained_reservations()
    spaces.pop()
    plan = MovementPlan(data, {"S": "slot"})
    assert not plan.summary() and not plan.retained_reservations()
    assert plan.related(plan.rows[0]) == spaces


def test_relocate_includes_the_old_home_and_does_not_double_count_an_exchange():
    spaces = [location(i, (1, 0, 0), (1, 1, 0)) for i in (1, 2, 3)]
    first = box(1, 1, 2)
    first["before"]["assigned_space_id"] = 3
    first["after"]["assigned_space_id"] = 2
    plan = MovementPlan(dict(items=[first, box(2, 2, 1)], spaces=spaces, mode="relocate"), {"S": "slot"})
    assert plan.related(plan.rows[0]) == [spaces[0], spaces[2], spaces[1]]
    assert not plan.summary() and not plan.retained_reservations()
