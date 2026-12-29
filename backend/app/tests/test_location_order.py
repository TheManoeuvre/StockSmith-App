"""The hand-set walk order of locations (docs/plan-pick-pack.md §4.1)."""

import pytest
from fastapi import HTTPException

from app.services import locations as locs
from app.services.locations_csv import export_locations_csv
from app.services import placements


async def _make(session, *names, parent=None):
    return [(await locs.create_location(session, n, parent)).id for n in names]


async def _listed(session):
    return [r.node.name for r in (await placements.tree_summary(session)).rows]


async def test_untouched_locations_are_natural_alphabetical(session):
    await _make(session, "Box10", "attic", "Box2")
    assert await _listed(session) == ["attic", "Box2", "Box10"]


async def test_hand_order_wins_and_new_locations_go_last(session):
    loft, office = await _make(session, "Loft", "Office")
    await locs.set_order(session, None, [office, loft])
    await _make(session, "Attic")
    assert await _listed(session) == ["Office", "Loft", "Attic"]


async def test_order_follows_the_tree(session):
    loft, office = await _make(session, "Loft", "Office")
    await _make(session, "Bay", parent=loft)
    await _make(session, "Shelf", parent=office)
    await locs.set_order(session, None, [office, loft])
    csv = await export_locations_csv(session)
    assert [line.split(",")[0] for line in csv.splitlines()[1:]] == [
        "Office",
        "Office > Shelf",
        "Loft",
        "Loft > Bay",
    ]


async def test_back_to_alphabetical(session):
    a, b = await _make(session, "A", "B")
    await locs.set_order(session, None, [b, a])
    await locs.set_order(session, None, None)
    assert await _listed(session) == ["A", "B"]


async def test_moving_a_location_forgets_its_place(session):
    a, b = await _make(session, "A", "B")
    await locs.set_order(session, None, [b, a])
    moved = await locs.move_location(session, b, a)
    assert moved.position is None


@pytest.mark.parametrize("pick", [lambda a, b: [a], lambda a, b: [a, a], lambda a, b: [a, b, 999]])
async def test_an_out_of_date_list_is_refused(session, pick):
    a, b = await _make(session, "A", "B")
    with pytest.raises(HTTPException) as err:
        await locs.set_order(session, None, pick(a, b))
    assert err.value.status_code == 409
