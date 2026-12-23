"""Bag/journey read endpoints (doc 09 §5; read model in doc 05 §8)."""

import uuid

import sqlalchemy as sa
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.modules.flights.models import Flight, StationProcessConfig
from bagflow.modules.identity.auth import Principal, require
from bagflow.modules.journey.milestones import (
    DEFAULT_MILESTONES,
    ObservedEvent,
    project_timeline,
)
from bagflow.modules.journey.models import Bag, BagJourney, CanonicalEvent
from bagflow.shared.clock import get_clock
from bagflow.shared.db import get_session
from bagflow.shared.errors import not_found

router = APIRouter(prefix="/api/v1", tags=["bags"])

OpsView = Depends(require("cases:view"))


def _scope_guard(principal: Principal, journey: BagJourney) -> None:
    """Station-scoped roles see only their own station's journeys — and
    out-of-scope reads 404 rather than leak existence (doc 10 §4)."""
    if not principal.in_station(journey.transfer_station_id):
        raise not_found(
            "JOURNEY_NOT_FOUND", f"journey {journey.id} not found"
        )


def _flight_view(f: Flight | None) -> dict | None:
    if f is None:
        return None
    return {
        "id": str(f.id),
        "flight_number": f.flight_number,
        "status": f.flight_status,
        "scheduled_departure_at": f.scheduled_departure_at,
        "estimated_departure_at": f.estimated_departure_at,
        "scheduled_arrival_at": f.scheduled_arrival_at,
        "estimated_arrival_at": f.estimated_arrival_at,
        "actual_arrival_at": f.actual_arrival_at,
        "baggage_cutoff_at": f.baggage_cutoff_at,
    }


@router.get("/bags/{bag_id}")
async def get_bag(
    bag_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    principal: Principal = OpsView,
) -> dict:
    bag = await session.get(Bag, bag_id)
    if bag is None:
        raise not_found("BAG_NOT_FOUND", f"bag {bag_id}")
    return {
        "id": str(bag.id),
        "bag_tag_reference": principal.bag_tag(bag.bag_tag_reference),
        "journey_reference": bag.journey_reference,
        "final_destination": bag.final_destination,
        "created_at": bag.created_at,
    }


@router.get("/bags/{bag_id}/journey")
async def get_bag_journey(
    bag_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    principal: Principal = OpsView,
) -> dict:
    bag = await session.get(Bag, bag_id)
    if bag is None:
        raise not_found("BAG_NOT_FOUND", f"bag {bag_id}")
    journey = (
        await session.execute(
            sa.select(BagJourney).where(BagJourney.bag_id == bag.id)
        )
    ).scalar_one_or_none()
    if journey is None:
        raise not_found("JOURNEY_NOT_FOUND", f"no journey for bag {bag_id}")
    _scope_guard(principal, journey)
    return await _journey_view(session, journey, principal)


@router.get("/bag-journeys/{journey_id}")
async def get_journey(
    journey_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    principal: Principal = OpsView,
) -> dict:
    journey = await session.get(BagJourney, journey_id)
    if journey is None:
        raise not_found("JOURNEY_NOT_FOUND", f"journey {journey_id}")
    _scope_guard(principal, journey)
    return await _journey_view(session, journey, principal)


@router.get("/bags/{bag_id}/events")
async def get_bag_events(
    bag_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    principal: Principal = OpsView,
    cursor: str | None = None,
    limit: int | None = None,
) -> dict:
    """Paged canonical timeline (09 §5, §1 cursor)."""
    from bagflow.shared import pagination

    bag = await session.get(Bag, bag_id)
    if bag is None:
        raise not_found("BAG_NOT_FOUND", f"bag {bag_id}")
    journey = (
        await session.execute(
            sa.select(BagJourney).where(BagJourney.bag_id == bag.id)
        )
    ).scalar_one_or_none()
    if journey is not None:
        _scope_guard(principal, journey)
    lim = pagination.clamp_limit(limit)
    q = sa.select(CanonicalEvent).where(CanonicalEvent.bag_id == bag.id)
    q = pagination.apply_cursor(
        q, CanonicalEvent.event_time, CanonicalEvent.id, cursor
    )
    events = (await session.execute(q.limit(lim + 1))).scalars().all()
    return pagination.page_envelope(
        events, lim, lambda e: _event_view(e, principal),
        sort_key=lambda e: e.event_time,
    )


def _event_view(e: CanonicalEvent, principal: Principal | None = None) -> dict:
    return {
        "id": str(e.id),
        "event_type": e.event_type,
        "bag_reference": (
            principal.bag_tag(e.bag_reference) if principal else e.bag_reference
        ),
        "event_time": e.event_time,
        "ingested_at": e.ingested_at,
        "location_reference": e.location_reference,
        "flight_reference": e.flight_reference,
        "confidence": e.confidence,
        "is_correction": e.is_correction,
        "supersedes_event_id": str(e.supersedes_event_id) if e.supersedes_event_id else None,
        "source_event_id": e.source_event_id,
        "schema_version": e.schema_version,
        "attributes": e.attributes,
    }


async def _journey_view(
    session: AsyncSession, journey: BagJourney, principal: Principal | None = None
) -> dict:
    events = (
        await session.execute(
            sa.select(CanonicalEvent)
            .where(CanonicalEvent.bag_journey_id == journey.id)
            .order_by(CanonicalEvent.event_time, CanonicalEvent.ingested_at)
        )
    ).scalars().all()
    superseded = {e.supersedes_event_id for e in events if e.supersedes_event_id}
    observed = [
        ObservedEvent(
            id=str(e.id), event_type=e.event_type, event_time=e.event_time,
            confidence=e.confidence.value, superseded=e.id in superseded,
        )
        for e in events
    ]
    cfg = (
        await session.execute(
            sa.select(StationProcessConfig).where(
                StationProcessConfig.station_id == journey.transfer_station_id
            )
        )
    ).scalar_one_or_none()
    template = (
        (cfg.transfer_milestone_windows or {}).get("milestones") if cfg else None
    ) or DEFAULT_MILESTONES
    inbound = (
        await session.get(Flight, journey.inbound_flight_id)
        if journey.inbound_flight_id
        else None
    )
    outbound = (
        await session.get(Flight, journey.outbound_flight_id)
        if journey.outbound_flight_id
        else None
    )
    inbound_arrival = (
        (inbound.actual_arrival_at or inbound.estimated_arrival_at or inbound.scheduled_arrival_at)
        if inbound else None
    )
    timeline = project_timeline(
        template, observed, inbound_arrival=inbound_arrival,
        cutoff=outbound.baggage_cutoff_at if outbound else None,
        now=get_clock().now(),
    )
    last = next(
        (e for e in events if str(e.id) == str(journey.last_confirmed_event_id)), None
    )
    bag = await session.get(Bag, journey.bag_id)
    return {
        "journey_id": str(journey.id),
        "bag_id": str(journey.bag_id),
        "bag_tag_reference": (
            principal.bag_tag(bag.bag_tag_reference)
            if principal and bag else (bag.bag_tag_reference if bag else None)
        ),
        "status": journey.journey_status,
        "data_quality": journey.data_quality,
        "quality_flags": journey.quality_flags,
        "inbound_flight": _flight_view(inbound),
        "outbound_flight": _flight_view(outbound),
        "last_confirmed_event": _event_view(last, principal) if last else None,
        "expected_next_event": journey.expected_next_event_type,
        "milestones": [
            {
                "type": m.type,
                "status": m.status,
                "due_at": m.due_at,
                "event_id": m.event_id,
                "event_time": m.event_time,
                "minutes_overdue": m.minutes_overdue,
            }
            for m in timeline.milestones
        ],
        "opened_at": journey.opened_at,
        "closed_at": journey.closed_at,
    }
