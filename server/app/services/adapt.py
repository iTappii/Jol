"""The weather changes the plan only by asking (SSOT §5, phase 4).

    forecasts (services/weather_store.py)
        -> `apply_forecast`   keeps each trip day's weather up to date
        -> `evaluate_trip`    tomorrow got worse / a storm over the mountains  -> a proposal
        -> `evaluate_rain_now` it rains and the next point is outdoors         -> a proposal
        -> the tourist accepts or declines (`accept`, `decline`)
        -> `notify`           the evening push

A proposal is a row (`PlanProposal`) with everything needed to describe and apply it. Nothing is
offered that could not be applied: each candidate is tried on a copy of the plan first
(`dayedit.check_ops`). Accepting goes through the same edit path as the tourist's own edits, so
versions, idempotency and the "does not fit" rule are the same.
"""

import logging
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.schemas_trip import DayVersion, EditBatch, EditOpIn, EditOpKind
from app.domain.hours import ALMATY
from app.domain.trip.adapt import (
    DayView,
    day_score,
    indoor_candidates,
    needs_indoor,
    storm_excursions,
    swap_candidates,
)
from app.domain.trip.config import RouteConfig
from app.domain.trip.dayedit import EditContext, Op, check_ops
from app.domain.trip.types import Condition, DayWeather, PlaceInfo
from app.domain.trip.weather import (
    city_cell,
    day_weather_from_dict,
    day_weather_to_dict,
    place_cell,
)
from app.domain.trip.weather_text import (
    indoor_texts,
    push_remove,
    push_swap,
    remove_texts,
    swap_texts,
)
from app.models import DayPlan, PlanProposal, Trip, User
from app.models.enums import ItemStatus, ProposalKind, ProposalStatus
from app.services import weather_store as store
from app.services.plan_edit import (
    EditDeps,
    EditRejected,
    VersionConflict,
    apply_edits,
    day_states,
    day_weather,
    load_places,
    trip_input,
)
from app.services.push import PushSender
from app.services.trips import load_trip

log = logging.getLogger("jol.adapt")

SWAP_TRIES = 4  # partners tried (each by a trial re-plan) for one worse day
RAIN_NOW_MAX_AGE_MIN = 60  # a "current weather" older than this says nothing about now


class ProposalGone(Exception):
    """The proposal was answered, expired, or the plan moved on under it (HTTP 409 / 410)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# --- helpers -------------------------------------------------------------------------------------


def now_almaty() -> datetime:
    return datetime.now(ALMATY)


def _city_dict(w: DayWeather) -> dict:
    """The shape `DayPlan.weather` has always had (the API's WeatherOut)."""
    d = day_weather_to_dict(w)
    d.pop("code", None)
    return d


def _views(trip: Trip, by_id: dict[int, PlaceInfo]) -> list[DayView]:
    out, prev_overnight = [], False
    for d in trip.day_plans:
        out.append(DayView(
            day_id=d.id, index=d.day_index, date=d.date,
            places=tuple(by_id[i.place_id] for i in d.items if i.place_id in by_id),
            city=day_weather(d),
            cells={k: day_weather_from_dict(v) for k, v in (d.cell_weather or {}).items()},
            is_excursion=d.is_excursion, overnight=d.overnight, prev_overnight=prev_overnight,
            started=any(i.status is not ItemStatus.planned for i in d.items),
            baseline=d.weather_score,
        ))
        prev_overnight = d.overnight
    return out


def active_trips(db: Session, today: date) -> list[Trip]:
    """Trips with dates that are not over yet."""
    rows = db.scalars(
        select(Trip).where(Trip.start_date.is_not(None),
                           Trip.start_date >= today - timedelta(days=31))
        .options(selectinload(Trip.day_plans).selectinload(DayPlan.items),
                 selectinload(Trip.stays), selectinload(Trip.wishes))
    ).unique()
    return [t for t in rows if t.start_date + timedelta(days=t.days - 1) >= today]


def open_proposals(db: Session, trip_id: uuid.UUID) -> list[PlanProposal]:
    return list(db.scalars(
        select(PlanProposal).where(PlanProposal.trip_id == trip_id,
                                   PlanProposal.status == ProposalStatus.proposed)
        .order_by(PlanProposal.created_at)
    ))


# --- forecasts -> trip days ----------------------------------------------------------------------


def apply_forecast(db: Session, cfg: RouteConfig, today: date) -> int:
    """Writes the latest daily forecast into the days of every active trip (today onwards).
    The plan itself is untouched: weather is not an edit, the day's version does not move."""
    daily = store.load_daily(db)
    city_key = city_cell(cfg).key
    city = daily.get(city_key)
    if not city:
        return 0
    n = 0
    stamp = datetime.now(UTC)
    for trip in active_trips(db, today):
        for row in trip.day_plans:
            if row.date is None or row.date < today or row.date not in city:
                continue
            row.weather = _city_dict(city[row.date])
            row.cell_weather = {
                k: day_weather_to_dict(v[row.date]) for k, v in daily.items()
                if k != city_key and row.date in v
            }
            row.weather_checked_at = stamp
            n += 1
    db.commit()
    return n


# --- proposals: finding them ---------------------------------------------------------------------


def expire_stale(db: Session, trip: Trip, now: datetime) -> None:
    """A proposal dies when its time is up or when a day it names was edited since."""
    versions = {d.id: d.version for d in trip.day_plans}
    items = {i.id: i for d in trip.day_plans for i in d.items}
    for p in open_proposals(db, trip.id):
        stale = p.expires_at is not None and p.expires_at <= now
        for day_id, version in (p.payload.get("versions") or {}).items():
            if versions.get(int(day_id)) != version:
                stale = True
        item_id = p.payload.get("item_id")
        if item_id is not None and (
            item_id not in items or items[item_id].status is not ItemStatus.planned
        ):
            stale = True
        if stale:
            p.status, p.resolved_at = ProposalStatus.expired, now


def _expiry(cfg: RouteConfig, now: datetime, day: date | None) -> datetime:
    """A suggestion is good for `proposal_ttl_hours`, and not past 10:00 of the day it is about
    (the plan's day starts at 09:30)."""
    latest = now + timedelta(hours=cfg.adapt.proposal_ttl_hours)
    if day is not None:
        morning = datetime(day.year, day.month, day.day, 10, 0, tzinfo=ALMATY)
        if morning > now:
            latest = min(latest, morning)
    return latest


def evaluate_trip(
    db: Session, trip: Trip, deps: EditDeps, today: date, now: datetime | None = None
) -> list[PlanProposal]:
    """Tomorrow got worse -> offer to swap days; a storm over a mountain trip -> offer to swap it
    away or take it out. Returns the proposals created. Commits."""
    cfg = deps.cfg
    now = now or now_almaty()
    expire_stale(db, trip, now)
    published, by_id = load_places(db, trip)
    views = _views(trip, by_id)
    states = day_states(trip)
    ctx = EditContext(cfg, by_id, {i.place_id for s in states.values() for i in s.items})
    prefs = trip_input(trip)
    kept = open_proposals(db, trip.id)

    busy: set[int] = set()  # days that already have, or just got, a suggestion
    for p in kept:
        if p.kind is ProposalKind.swap_days:
            busy |= {p.payload["day_id"], p.payload["other_id"]}
        elif p.day_id is not None:
            busy.add(p.day_id)

    created: list[PlanProposal] = []
    row_of = {d.id: d for d in trip.day_plans}

    def fits(ops: list[Op]) -> bool:
        return check_ops(states, ops, prefs, published, ctx, metrics=deps.metrics,
                         solver=deps.settings.route_solver)

    # 1. tomorrow got worse / storm: trade days
    for first in swap_candidates(cfg, views, today):
        day_id = first.day_id
        if day_id in busy:
            continue
        tried: set[int] = set(busy)
        for _ in range(SWAP_TRIES):
            found = swap_candidates(cfg, views, today, only={day_id}, exclude={day_id: tried})
            if not found:
                break
            c = found[0]
            if fits([Op("swap_days", c.day_id, to_day_id=c.other_id)]):
                a, b = row_of[c.day_id], row_of[c.other_id]
                cond = day_weather(a).condition if c.reason == "drop" else Condition.storm
                created.append(_new(trip, ProposalKind.swap_days, a.id, {
                    "day_id": a.id, "other_id": b.id, "reason": c.reason,
                    "condition": cond.value, "date": a.date.isoformat() if a.date else None,
                    "day_no": a.day_index + 1, "other_no": b.day_index + 1,
                    "score_now": round(c.score_now, 3), "score_before": round(c.score_before, 3),
                    "score_after": round(c.score_after, 3),
                    "versions": {str(a.id): a.version, str(b.id): b.version},
                }, _expiry(cfg, now, a.date)))
                busy |= {a.id, b.id}
                break
            tried.add(c.other_id)

    # 2. a storm over a mountain trip that no swap rescued: offer to take it out of the plan
    storm_days = storm_excursions(cfg, views, today)
    for view in storm_days:
        if view.day_id in busy:
            continue
        row = row_of[view.day_id]
        item = next((i for i in row.items if by_id[i.place_id].is_day_trip), None)
        if item is None:
            continue
        ops = [Op("remove", row.id, item_id=item.id), Op("rebuild", row.id)]
        if not fits(ops):
            continue
        created.append(_new(trip, ProposalKind.remove_excursion, row.id, {
            "day_id": row.id, "item_id": item.id, "place_id": item.place_id,
            "condition": Condition.storm.value, "date": row.date.isoformat() if row.date else None,
            "day_no": row.day_index + 1, "versions": {str(row.id): row.version},
        }, _expiry(cfg, now, row.date)))
        busy.add(row.id)

    _sync_storm_warnings(trip, storm_days)
    _ratchet_baselines(cfg, views, row_of, busy)
    db.add_all(created)
    db.commit()
    log.info("trip %s: %d proposals", trip.id, len(created))
    return created


def _new(trip: Trip, kind: ProposalKind, day_id: int, payload: dict, expires: datetime
         ) -> PlanProposal:
    return PlanProposal(id=uuid.uuid4(), trip_id=trip.id, kind=kind, day_id=day_id,
                        status=ProposalStatus.proposed, payload=payload, expires_at=expires)


def _sync_storm_warnings(trip: Trip, storm_days: list[DayView]) -> None:
    """A storm over a mountain trip is also a plain warning on the trip, whether or not a
    proposal could be made."""
    fresh = [{"code": "excursion_storm", "params": {"day": d.index, "place_id": p.id}}
             for d in storm_days for p in d.places if p.is_day_trip][:20]
    trip.warnings = [w for w in trip.warnings or [] if w["code"] != "excursion_storm"] + fresh


def _ratchet_baselines(cfg: RouteConfig, views: list[DayView], rows: dict[int, DayPlan],
                       busy: set[int]) -> None:
    """The reference for "got worse by 0.3" follows the plan up, never down: a day that was fine
    and slips little by little is still caught, a day that recovers is judged from there."""
    for v in views:
        row = rows[v.day_id]
        if v.started or v.date is None or v.day_id in busy:
            continue
        now = day_score(cfg, v)
        row.weather_score = now if row.weather_score is None else max(row.weather_score, now)


def evaluate_rain_now(
    db: Session, trip: Trip, deps: EditDeps, now: datetime | None = None
) -> PlanProposal | None:
    """It rains where the next point is and the next point is outdoors -> an indoor place within
    20 minutes. Clears the suggestion when the rain has stopped. Commits."""
    now = now or now_almaty()
    expire_stale(db, trip, now)
    row = next((d for d in trip.day_plans if d.date == now.date()), None)
    existing = [p for p in open_proposals(db, trip.id)
                if p.kind is ProposalKind.indoor_alternative]
    result = None
    if row is not None:
        result = _rain_now(db, trip, row, existing, deps, now)
    for p in existing:
        if p is not result and p.status is ProposalStatus.proposed and (
            result is None or p.payload.get("item_id") != result.payload.get("item_id")
        ):
            p.status, p.resolved_at = ProposalStatus.expired, now  # the rain stopped or moved on
    db.commit()
    return result if result is not None and result.id is not None else None


def _rain_now(db: Session, trip: Trip, row: DayPlan, existing: list[PlanProposal],
              deps: EditDeps, now: datetime) -> PlanProposal | None:
    cfg = deps.cfg
    nxt = next((i for i in row.items if i.status is ItemStatus.planned), None)
    if nxt is None:
        return None
    published, by_id = load_places(db, trip)
    place = by_id[nxt.place_id]
    keys = [place_cell(cfg, place).key, city_cell(cfg).key]
    current = store.load_current(db, keys)
    sample = next((current[k] for k in keys if k in current), None)
    if sample is None:
        return None
    weather, fetched = sample
    if (now - fetched) > timedelta(minutes=RAIN_NOW_MAX_AGE_MIN):
        return None
    if not needs_indoor(weather.condition, place):
        return None
    same = next((p for p in existing if p.payload.get("item_id") == nxt.id), None)
    if same is not None:
        return same
    states = day_states(trip)
    ctx = EditContext(cfg, by_id, {i.place_id for s in states.values() for i in s.items})
    prefs = trip_input(trip)
    when = now.replace(tzinfo=None)
    good: list[int] = []
    for cand in indoor_candidates(cfg, place, published, ctx.used, when,
                                  styles=prefs.styles):
        ops = [Op("replace", row.id, item_id=nxt.id, place_id=cand.id)]
        if check_ops(states, ops, prefs, published, ctx, metrics=deps.metrics,
                     solver=deps.settings.route_solver):
            good.append(cand.id)
        if len(good) == 3:
            break
    if not good:
        return None
    proposal = _new(trip, ProposalKind.indoor_alternative, row.id, {
        "day_id": row.id, "item_id": nxt.id, "place_id": nxt.place_id, "alternatives": good,
        "condition": weather.condition.value, "temp": weather.temp,
        "minutes": cfg.adapt.rain_now_minutes, "versions": {str(row.id): row.version},
    }, now + timedelta(minutes=cfg.adapt.banner_ttl_min))
    db.add(proposal)
    return proposal


# --- proposals: answering them -------------------------------------------------------------------


def _batch(proposal: PlanProposal, alternative: int | None) -> EditBatch:
    p = proposal.payload
    versions = [DayVersion(day_id=int(k), version=v) for k, v in (p.get("versions") or {}).items()]
    kind = proposal.kind
    if kind is ProposalKind.swap_days:
        ops = [EditOpIn(op=EditOpKind.swap_days, day_id=p["day_id"], to_day_id=p["other_id"])]
    elif kind is ProposalKind.remove_excursion:
        ops = [EditOpIn(op=EditOpKind.remove, day_id=p["day_id"], item_id=p["item_id"]),
               EditOpIn(op=EditOpKind.rebuild, day_id=p["day_id"])]
    else:
        chosen = alternative if alternative is not None else p["alternatives"][0]
        if chosen not in p["alternatives"]:
            raise ProposalGone("bad_request")
        ops = [EditOpIn(op=EditOpKind.replace, day_id=p["day_id"], item_id=p["item_id"],
                        place_id=chosen)]
    # a retry of the same acceptance is a no-op: the edit layer remembers this client id
    return EditBatch(client_id=f"proposal-{proposal.id.hex}", base_versions=versions, ops=ops)


def get_proposal(db: Session, trip: Trip, proposal_id: str) -> PlanProposal | None:
    try:
        key = uuid.UUID(proposal_id)
    except ValueError:
        return None
    return db.scalar(select(PlanProposal).where(PlanProposal.id == key,
                                                PlanProposal.trip_id == trip.id))


def accept(db: Session, trip: Trip, proposal: PlanProposal, deps: EditDeps,
           alternative: int | None = None) -> Trip:
    """Applies the proposal as an ordinary edit. Raises `ProposalGone` when it cannot be applied
    any more and `EditRejected` when the plan no longer fits it."""
    now = datetime.now(UTC)
    if proposal.status is ProposalStatus.accepted:  # the answer got lost: same result again
        return apply_edits(db, trip, _batch(proposal, alternative), deps)
    if proposal.status is not ProposalStatus.proposed:
        raise ProposalGone("proposal_gone")
    if proposal.expires_at is not None and proposal.expires_at <= now:
        proposal.status, proposal.resolved_at = ProposalStatus.expired, now
        db.commit()
        raise ProposalGone("proposal_gone")
    batch = _batch(proposal, alternative)
    try:
        updated = apply_edits(db, trip, batch, deps)
    except VersionConflict:
        proposal.status, proposal.resolved_at = ProposalStatus.expired, now
        db.commit()
        raise ProposalGone("proposal_stale") from None
    except EditRejected:
        proposal.status, proposal.resolved_at = ProposalStatus.expired, now
        db.commit()
        raise
    proposal.status, proposal.resolved_at = ProposalStatus.accepted, now
    if proposal.kind is ProposalKind.remove_excursion:  # the warning was about the removed trip
        day = proposal.payload.get("day_no", 0) - 1
        updated.warnings = [
            w for w in updated.warnings or []
            if not (w["code"] == "excursion_storm" and (w.get("params") or {}).get("day") == day)
        ]
    db.commit()
    return updated


def decline(db: Session, trip: Trip, proposal: PlanProposal, cfg: RouteConfig) -> None:
    """The tourist said no: the plan stays, and the day is judged from today's forecast from now
    on, so the same drop is not offered again tomorrow."""
    if proposal.status is not ProposalStatus.proposed:
        return
    proposal.status, proposal.resolved_at = ProposalStatus.declined, datetime.now(UTC)
    _, by_id = load_places(db, trip)
    views = {v.day_id: v for v in _views(trip, by_id)}
    rows = {d.id: d for d in trip.day_plans}
    for day_id in {proposal.payload.get("day_id"), proposal.payload.get("other_id")} - {None}:
        if day_id in views and day_id in rows:
            rows[day_id].weather_score = day_score(cfg, views[day_id])
    db.commit()


# --- texts and push ------------------------------------------------------------------------------


def proposal_texts(db: Session, trip: Trip, proposal: PlanProposal, today: date
                   ) -> tuple[str, str]:
    """(title, body) in the trip language."""
    lang = trip.language.value
    p = proposal.payload
    day = date.fromisoformat(p["date"]) if p.get("date") else None
    if proposal.kind is ProposalKind.swap_days:
        return swap_texts(lang, Condition(p["condition"]), day, today, p["day_no"], p["other_no"])
    names = _names(db, trip, [p.get("place_id"), *(p.get("alternatives") or [])])
    if proposal.kind is ProposalKind.remove_excursion:
        return remove_texts(lang, day, today, names.get(p["place_id"], "…"))
    first = (p.get("alternatives") or [None])[0]
    return indoor_texts(lang, names.get(p["place_id"], "…"), names.get(first, "…"),
                        int(p.get("minutes", 20)))


def _names(db: Session, trip: Trip, ids: list[int | None]) -> dict[int, str]:
    from app.models import Place

    wanted = [i for i in ids if i is not None]
    if not wanted:
        return {}
    rows = db.scalars(select(Place).where(Place.id.in_(wanted)))
    return {p.id: p.name(trip.language) for p in rows}


def notify(db: Session, proposals: list[PlanProposal], sender: PushSender, today: date) -> int:
    """The evening push for new swap / storm proposals of saved trips. Returns how many went."""
    sent = 0
    for proposal in proposals:
        if proposal.kind is ProposalKind.indoor_alternative or proposal.notified_at is not None:
            continue
        trip = load_trip(db, proposal.trip_id)
        user = db.get(User, trip.user_id) if trip and trip.user_id else None
        if trip is None or user is None or not user.apns_token:
            continue
        lang = trip.language.value
        p = proposal.payload
        day = date.fromisoformat(p["date"]) if p.get("date") else None
        if proposal.kind is ProposalKind.swap_days:
            title, body = push_swap(lang, Condition(p["condition"]), day, today, p["day_no"],
                                    p["other_no"])
        else:
            names = _names(db, trip, [p["place_id"]])
            title, body = push_remove(lang, day, today, names.get(p["place_id"], "…"))
        result = sender.send(user.apns_token, title, body,
                             {"proposal_id": str(proposal.id), "trip_id": str(trip.id),
                              "kind": proposal.kind.value})
        if result == "invalid":
            user.apns_token = None
        elif result == "ok":
            proposal.notified_at = datetime.now(UTC)
            sent += 1
    db.commit()
    return sent

