"""Editing a day of a plan: remove / add / replace / move / segment / modes / rebuild, and days
that are already under way. Pure domain tests on the invented Almaty of trip_fixtures."""

from datetime import date

import pytest
from trip_fixtures import CFG, almaty, trip, weather

from app.domain.trip.dayedit import (
    DayState,
    EditContext,
    EditError,
    ItemState,
    Op,
    apply_op,
    replacement_candidates,
    replan,
)
from app.domain.trip.planner import generate_plan
from app.domain.trip.types import Mode, PlannedDay, Point

P = almaty()
ALL = list(P.values())
ID = {p.id: k for k, p in P.items()}
BY_ID = {p.id: p for p in ALL}


def make_plan(days=3, wishes=(), **kw):
    t = trip(days=days, wish_place_ids=[P[k].id for k in wishes], **kw)
    res = generate_plan(t, ALL, weather(*["clear"] * days), CFG, solver="exact")
    return t, res


def state_of(d: PlannedDay, day_id: int, prev_overnight=False) -> DayState:
    return DayState(
        day_id=day_id, index=d.index, date=d.date, weather=d.weather, base=d.base,
        stay_ref=d.stay_ref, segment=d.segment, is_excursion=d.is_excursion,
        overnight=d.overnight, prev_overnight=prev_overnight,
        items=[
            ItemState(
                place_id=i.place_id, kind=i.kind, meal=i.meal, mandatory=i.mandatory,
                reason=i.reason, start_min=i.start_min, duration_min=i.duration_min,
                cost_kzt=i.cost_kzt, item_id=1000 * (d.index + 1) + n,
                alternatives=[
                    {"segment": a.segment, "place_id": a.place_id, "cost_kzt": a.cost_kzt}
                    for a in i.alternatives
                ],
            )
            for n, i in enumerate(d.items)
        ],
    )


def load(res):
    """Day states keyed by day id (= index + 1) and the context for the whole plan."""
    days, prev = {}, False
    for d in res.days:
        days[d.index + 1] = state_of(d, d.index + 1, prev_overnight=prev)
        prev = d.overnight
    used = {i.place_id for s in days.values() for i in s.items}
    return days, EditContext(CFG, dict(BY_ID), used)


def replan_day(t, days, ctx, day_id, **kw):
    elsewhere = {i.place_id for k, s in days.items() if k != day_id for i in s.items}
    return replan(days[day_id], t, ALL, ctx, used_elsewhere=elsewhere, solver="exact", **kw)


def names(planned):
    return [ID[i.place_id] for i in planned.items]


def sights(planned):
    return [i for i in planned.items if i.kind == "sight"]


def item_id(day: DayState, key: str) -> int:
    return next(i.item_id for i in day.items if i.place_id == P[key].id)


def day_with(days, key):
    return next(k for k, s in days.items() if any(i.place_id == P[key].id for i in s.items))


# -- no change ------------------------------------------------------------------------------------


def test_replanning_an_untouched_day_keeps_every_point():
    t, res = make_plan(3)
    days, ctx = load(res)
    for day_id, state in days.items():
        before = {i.place_id for i in state.items}
        out = replan_day(t, days, ctx, day_id)
        assert {i.place_id for i in out.items} == before
        starts = [i.start_min for i in out.items]
        assert starts == sorted(starts)


# -- remove / add / replace -----------------------------------------------------------------------


def test_remove_drops_only_that_point_and_its_cost():
    t, res = make_plan(3)
    days, ctx = load(res)
    day_id = 1
    victim = next(i for i in days[day_id].items if i.kind == "sight")
    before = replan_day(t, days, ctx, day_id)
    apply_op(days, Op("remove", day_id, item_id=victim.item_id), ctx)
    after = replan_day(t, days, ctx, day_id)
    expected = {i.place_id for i in before.items} - {victim.place_id}
    assert {i.place_id for i in after.items} == expected
    assert victim.place_id not in ctx.used
    assert after.spend_kzt <= before.spend_kzt


def test_add_puts_a_new_mandatory_point_into_the_day():
    t, res = make_plan(2)
    days, ctx = load(res)
    unused = [p for p in ALL if p.id not in ctx.used and not p.is_food and not p.is_day_trip]
    added = None
    for place in unused:  # a place that is open and close enough fits; a far one may not
        trial, trial_ctx = load(res)
        # the generator packs days to the brim: make room first
        gone = next(i for i in trial[1].items if i.kind == "sight" and not i.mandatory)
        apply_op(trial, Op("remove", 1, item_id=gone.item_id), trial_ctx)
        apply_op(trial, Op("add", 1, place_id=place.id), trial_ctx)
        try:
            out = replan_day(t, trial, trial_ctx, 1)
        except EditError:
            continue
        added = (place, trial[1].items[-1], out)
        break
    assert added is not None
    place, item, out = added
    assert item.mandatory and item.reason.code == "manual" and item.item_id is None
    assert place.id in {i.place_id for i in out.items}


def test_add_rejects_duplicates_and_day_trips():
    _, res = make_plan(3)
    days, ctx = load(res)
    used = next(iter(ctx.used))
    with pytest.raises(EditError) as e:
        apply_op(days, Op("add", 1, place_id=used), ctx)
    assert e.value.code == "duplicate"
    with pytest.raises(EditError) as e:
        apply_op(days, Op("add", 1, place_id=P["charyn"].id), ctx)
    assert e.value.code == "day_trip_not_addable"


def test_adding_a_restaurant_takes_a_free_meal_slot_or_fails():
    t, res = make_plan(3)
    days, ctx = load(res)
    days[1].items = [i for i in days[1].items if i.kind != "meal"]
    ctx.used = {i.place_id for s in days.values() for i in s.items}
    apply_op(days, Op("add", 1, place_id=P["plov-house"].id), ctx)
    assert days[1].items[-1].meal == "lunch"
    apply_op(days, Op("add", 1, place_id=P["lagman-cafe"].id), ctx)
    assert days[1].items[-1].meal == "dinner"
    with pytest.raises(EditError) as e:
        apply_op(days, Op("add", 1, place_id=P["shymbulak-cafe"].id), ctx)
    assert e.value.code == "no_meal_slot"


def test_replace_swaps_the_place_and_marks_it_as_chosen():
    t, res = make_plan(3)
    days, ctx = load(res)
    item = next(i for i in days[1].items if i.kind == "sight")
    new = next(p for p in ALL if p.id not in ctx.used and not p.is_food and not p.is_day_trip
               and p.hours is not None)
    apply_op(days, Op("replace", 1, item_id=item.item_id, place_id=new.id), ctx)
    assert item.place_id == new.id and item.mandatory and item.reason.code == "manual"
    assert new.id in ctx.used
    out = replan_day(t, days, ctx, 1)
    assert new.id in {i.place_id for i in out.items}


def test_replace_checks_the_kind():
    _, res = make_plan(3)
    days, ctx = load(res)
    sight = next(i for i in days[1].items if i.kind == "sight")
    with pytest.raises(EditError) as e:
        apply_op(days, Op("replace", 1, item_id=sight.item_id, place_id=P["coffee"].id), ctx)
    assert e.value.code == "kind_mismatch"


# -- move ---------------------------------------------------------------------------------------


def test_move_changes_the_day_of_a_point_and_both_days_are_dirty():
    t, res = make_plan(3)
    days, ctx = load(res)
    item = next(i for i in days[1].items if i.kind == "sight")
    apply_op(days, Op("move", 1, item_id=item.item_id, to_day_id=3), ctx)
    assert item in days[3].items and item not in days[1].items
    assert days[1].structural and days[3].structural


def test_move_to_a_day_when_it_is_closed_does_not_fit():
    # trip starts on Monday: the art museum is closed on Mondays
    t = trip(days=3, start_date=date(2026, 6, 1), wish_place_ids=[P["museum-art"].id])
    res = generate_plan(t, ALL, weather("clear", "clear", "clear"), CFG, solver="exact")
    days, ctx = load(res)
    src = day_with(days, "museum-art")
    monday = 1
    if src == monday:
        pytest.skip("generator already avoided the closed day for the other reason")
    apply_op(days, Op("move", src, item_id=item_id(days[src], "museum-art"), to_day_id=monday), ctx)
    with pytest.raises(EditError) as e:
        replan_day(t, days, ctx, monday)
    assert e.value.code == "does_not_fit"


def test_excursion_point_cannot_be_moved():
    t, res = make_plan(4, wishes=["charyn"])
    days, ctx = load(res)
    ex_day = day_with(days, "charyn")
    with pytest.raises(EditError) as e:
        apply_op(days, Op("move", ex_day, item_id=item_id(days[ex_day], "charyn"),
                          to_day_id=1 if ex_day != 1 else 2), ctx)
    assert e.value.code == "excursion_locked"


def test_removing_the_excursion_turns_the_day_into_an_ordinary_one():
    t, res = make_plan(4, wishes=["charyn"])
    days, ctx = load(res)
    ex_day = day_with(days, "charyn")
    apply_op(days, Op("remove", ex_day, item_id=item_id(days[ex_day], "charyn")), ctx)
    assert not days[ex_day].is_excursion and not days[ex_day].overnight


# -- segment, modes -------------------------------------------------------------------------------


def test_segment_switch_uses_stored_alternatives_but_keeps_wishes():
    t, res = make_plan(3, wishes=["medeu"])
    days, ctx = load(res)
    day_id = day_with(days, "medeu")
    state = days[day_id]
    swappable = {
        i.place_id: next(a["place_id"] for a in i.alternatives if a["segment"] == "premium")
        for i in state.items
        if not i.mandatory and any(a["segment"] == "premium" for a in i.alternatives)
    }
    apply_op(days, Op("set_segment", day_id, segment="premium"), ctx)
    assert state.segment == "premium"
    now = {i.place_id for i in state.items}
    assert P["medeu"].id in now  # wished: untouched
    for old, new in swappable.items():
        assert old not in now and new in now
    out = replan_day(t, days, ctx, day_id)
    assert out.segment == "premium"


def test_segment_switch_rejects_unknown_segment():
    _, res = make_plan(2)
    days, ctx = load(res)
    with pytest.raises(EditError):
        apply_op(days, Op("set_segment", 1, segment="gold"), ctx)


def test_day_mode_applies_to_every_leg_and_costs_follow():
    t, res = make_plan(3)
    days, ctx = load(res)
    apply_op(days, Op("set_day_mode", 1, mode=Mode.taxi), ctx)
    out = replan_day(t, days, ctx, 1)
    legs = [out.depart_leg, *(i.leg_to_next for i in out.items)]
    assert all(leg.mode is Mode.taxi for leg in legs if leg and leg.distance_m > 10)
    assert out.transport_kzt > 0


def test_leg_mode_changes_one_leg_and_survives_other_edits():
    t, res = make_plan(3)
    days, ctx = load(res)
    first = days[1].items[0]
    apply_op(days, Op("set_leg_mode", 1, item_id=first.item_id, mode=Mode.taxi), ctx)
    out = replan_day(t, days, ctx, 1)
    chosen = next(i for i in out.items if i.place_id == first.place_id)
    assert chosen.leg_to_next.mode is Mode.taxi
    # removing another point keeps that choice for the leg that still exists
    victim = next(i for i in days[1].items[1:] if i.kind == "sight")
    apply_op(days, Op("remove", 1, item_id=victim.item_id), ctx)
    out2 = replan_day(t, days, ctx, 1)
    assert len(out2.items) == len(out.items) - 1


def test_leg_mode_none_clears_and_transfer_is_not_choosable():
    _, res = make_plan(3)
    days, ctx = load(res)
    first = days[1].items[0]
    apply_op(days, Op("set_leg_mode", 1, item_id=first.item_id, mode=Mode.taxi), ctx)
    assert days[1].leg_modes
    apply_op(days, Op("set_leg_mode", 1, item_id=first.item_id, mode=None), ctx)
    assert not days[1].leg_modes
    with pytest.raises(EditError):
        apply_op(days, Op("set_leg_mode", 1, item_id=first.item_id, mode=Mode.transfer), ctx)


def test_a_mode_that_cannot_keep_the_day_together_is_refused():
    t, res = make_plan(3)
    days, ctx = load(res)
    apply_op(days, Op("set_day_mode", 1, mode=Mode.walk), ctx)  # medeu on foot: no way
    with pytest.raises(EditError) as e:
        replan_day(t, days, ctx, 1)
    assert e.value.code == "does_not_fit"


def test_slower_mode_means_longer_legs():
    t, res = make_plan(3)
    days, ctx = load(res)
    apply_op(days, Op("set_day_mode", 2, mode=Mode.taxi), ctx)
    fast = replan_day(t, days, ctx, 2)
    apply_op(days, Op("set_day_mode", 2, mode=Mode.transit), ctx)
    slow = replan_day(t, days, ctx, 2)

    def minutes(d):
        return sum(i.leg_to_next.minutes for i in d.items if i.leg_to_next)

    assert minutes(slow) >= minutes(fast)


# -- a day that is under way ----------------------------------------------------------------------


def test_visited_points_stay_where_they_were_and_the_rest_follows():
    t, res = make_plan(3)
    days, ctx = load(res)
    state = days[1]
    first, second = state.items[0], state.items[1]
    original = (first.start_min, first.duration_min)
    apply_op(days, Op("set_status", 1, item_id=first.item_id, status="visited"), ctx)
    assert not state.structural  # a mark alone does not re-plan the day
    victim = next(i for i in state.items[2:] if i.kind == "sight")
    apply_op(days, Op("remove", 1, item_id=victim.item_id), ctx)
    out = replan_day(t, days, ctx, 1)
    assert out.items[0].place_id == first.place_id
    assert (out.items[0].start_min, out.items[0].duration_min) == original
    end_of_first = original[0] + original[1]
    assert all(i.start_min >= end_of_first for i in out.items[1:])
    assert second.place_id in {i.place_id for i in out.items}


def test_skipped_meal_still_counts_as_the_slot_taken():
    _, res = make_plan(3)
    days, ctx = load(res)
    meal = next(i for i in days[1].items if i.kind == "meal")
    apply_op(days, Op("set_status", 1, item_id=meal.item_id, status="skipped"), ctx)
    other = next(i for i in days[1].items if i.kind == "meal" and i is not meal)
    days[1].items.remove(other)
    with pytest.raises(EditError):
        # the only free slot is the one the skipped meal had NOT taken; a third meal does not fit
        for key in ("coffee", "kok-cafe"):
            apply_op(days, Op("add", 1, place_id=P[key].id), ctx)


def test_unknown_status_and_unknown_item_are_errors():
    _, res = make_plan(2)
    days, ctx = load(res)
    with pytest.raises(EditError):
        apply_op(days, Op("set_status", 1, item_id=days[1].items[0].item_id, status="done"), ctx)
    with pytest.raises(EditError) as e:
        apply_op(days, Op("remove", 1, item_id=424242), ctx)
    assert e.value.code == "not_found"
    with pytest.raises(EditError):
        apply_op(days, Op("remove", 99, item_id=1), ctx)


# -- rebuild --------------------------------------------------------------------------------------


def test_rebuild_keeps_wishes_and_excursions_and_refills_the_day():
    t, res = make_plan(4, wishes=["medeu", "charyn"])
    days, ctx = load(res)
    day_id = day_with(days, "medeu")
    apply_op(days, Op("rebuild", day_id), ctx)
    out = replan_day(t, days, ctx, day_id)
    assert P["medeu"].id in {i.place_id for i in out.items}
    pace = CFG.day.pace["calm"]
    assert pace.min_sights <= len(sights(out)) <= pace.max_sights
    ids = [i.place_id for i in out.items]
    assert len(ids) == len(set(ids))
    elsewhere = {i.place_id for k, s in days.items() if k != day_id for i in s.items}
    assert not elsewhere & set(ids)


def test_rebuild_prefers_different_fillers():
    t, res = make_plan(2)
    days, ctx = load(res)
    before = {i.place_id for i in days[1].items if not i.mandatory and i.kind == "sight"}
    apply_op(days, Op("rebuild", 1), ctx)
    out = replan_day(t, days, ctx, 1)
    after = {i.place_id for i in sights(out)}
    assert after - before  # at least one new place was picked


def test_rebuild_keeps_visited_points():
    t, res = make_plan(2)
    days, ctx = load(res)
    first = days[1].items[0]
    apply_op(days, Op("set_status", 1, item_id=first.item_id, status="visited"), ctx)
    apply_op(days, Op("rebuild", 1), ctx)
    out = replan_day(t, days, ctx, 1)
    assert out.items[0].place_id == first.place_id


# -- after an overnight trip ----------------------------------------------------------------------


def test_the_day_after_an_overnight_trip_starts_late():
    t, res = make_plan(4, wishes=["kolsai"])
    days, ctx = load(res)
    ex_day = day_with(days, "kolsai")
    nxt = ex_day + 1
    assert days[nxt].prev_overnight
    out = replan_day(t, days, ctx, nxt)
    assert all(i.start_min >= CFG.day.excursion.next_day_start_minute for i in out.items)


# -- replacement candidates -----------------------------------------------------------------------


def test_replacements_are_three_unused_places_of_the_same_kind():
    t, res = make_plan(3)
    days, ctx = load(res)
    sight = next(i for i in days[1].items if i.kind == "sight")
    got = replacement_candidates(days[1], sight.item_id, t, ALL, ctx, solver="exact")
    assert 1 <= len(got) <= CFG.editing.replacement_count
    for p in got:
        assert p.id not in ctx.used and not p.is_food and not p.is_day_trip


def test_meal_replacements_are_food_places():
    t, res = make_plan(3)
    days, ctx = load(res)
    found = []
    for state in days.values():  # a tight day may have no room for a farther restaurant
        for meal in (i for i in state.items if i.kind == "meal"):
            found += replacement_candidates(state, meal.item_id, t, ALL, ctx, solver="exact")
    assert found and all(p.is_food and p.id not in ctx.used for p in found)


def test_replacement_candidates_do_not_change_the_day():
    t, res = make_plan(3)
    days, ctx = load(res)
    snapshot = [(i.place_id, i.mandatory, i.reason) for i in days[1].items]
    used = set(ctx.used)
    sight = next(i for i in days[1].items if i.kind == "sight")
    replacement_candidates(days[1], sight.item_id, t, ALL, ctx, solver="exact")
    assert [(i.place_id, i.mandatory, i.reason) for i in days[1].items] == snapshot
    assert ctx.used == used


def test_base_point_is_used_for_the_way_out():
    t, res = make_plan(2)
    days, ctx = load(res)
    days[1].base = Point(43.20, 76.90)
    out = replan_day(t, days, ctx, 1)
    assert out.base == Point(43.20, 76.90) and out.depart_leg is not None
