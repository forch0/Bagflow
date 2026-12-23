"""Normalisation + consumer processing (doc 04 §3 stages 4-6).

process_raw_event: raw_event → canonical_event → journey projection /
flight side effects → audit → canonical topic publish.
"""

import logging
from datetime import timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.contracts.enums import (
    BAG_SCOPED_EVENTS,
    ActorType,
    Confidence,
    EventType,
    FlightStatus,
    ValidationStatus,
)
from bagflow.contracts.enums import INBOUND_CLASS_EVENTS as _INBOUND_CLASS
from bagflow.contracts.enums import JOURNEY_START_EVENTS as _JOURNEY_START
from bagflow.contracts.enums import OUTBOUND_CLASS_EVENTS as _OUTBOUND_CLASS
from bagflow.contracts.events import EventEnvelope
from bagflow.modules.flights.models import Flight, StationProcessConfig
from bagflow.modules.identity.models import Station
from bagflow.modules.ingestion.models import RawEvent
from bagflow.modules.journey.models import Bag, BagJourney, CanonicalEvent
from bagflow.modules.journey.projector import project_journey
from bagflow.shared import audit
from bagflow.shared.broker import TOPIC_CANONICAL, EventBroker
from bagflow.shared.clock import get_clock
from bagflow.shared.errors import bad_request
from bagflow.shared.ids import new_id

log = logging.getLogger(__name__)

# flight matching window: a flight reference matches a flight departing
# within ±36h of the event time (covers inbound arrival offsets)
_FLIGHT_WINDOW = timedelta(hours=36)


async def process_raw_event(
    session: AsyncSession, broker: EventBroker, raw_event_id: str
) -> CanonicalEvent | None:
    """Normalise one raw event. Idempotent on raw_event_id."""
    import uuid as _uuid

    raw = (
        await session.execute(
            sa.select(RawEvent).where(RawEvent.id == _uuid.UUID(raw_event_id))
        )
    ).scalar_one()
    if raw.processed_at is not None:
        return None  # idempotent: already normalised
    if raw.validation_status == ValidationStatus.QUARANTINED:
        raw.processed_at = get_clock().now()
        return None

    from bagflow.shared.payload_store import get_payload_store

    payload = await get_payload_store().get(raw.payload_object_key)
    env = EventEnvelope.model_validate_json(payload)

    existing = (
        await session.execute(
            sa.select(CanonicalEvent).where(CanonicalEvent.raw_event_id == raw.id)
        )
    ).scalar_one_or_none()
    if existing:
        raw.processed_at = get_clock().now()
        return existing

    station = (
        await session.execute(
            sa.select(Station).where(Station.airport_code == env.station)
        )
    ).scalar_one()

    flight = await _resolve_flight(session, env)
    supersedes_id = await _resolve_supersede(session, env)
    quality_flags: list[str] = []

    bag = await _resolve_bag(session, env, station, quality_flags)
    journey = await _resolve_journey(session, env, station, flight, bag)
    if flight is None and env.flight_reference:
        quality_flags.append("UNRESOLVED_FLIGHT")

    attributes = dict(env.attributes)
    if quality_flags:
        attributes["quality_flags"] = sorted(set(quality_flags))
    confidence = env.confidence
    if "UNRESOLVED_BAG" in quality_flags:
        confidence = Confidence.UNKNOWN

    canonical = CanonicalEvent(
        id=new_id(),
        raw_event_id=raw.id,
        bag_journey_id=journey.id if journey else None,
        bag_id=bag.id if bag else None,
        event_type=env.event_type,
        event_time=env.event_time,
        ingested_at=raw.received_at,
        station_id=station.id,
        flight_id=flight.id if flight else None,
        location_reference=env.location_reference,
        confidence=confidence,
        supersedes_event_id=supersedes_id,
        is_correction=supersedes_id is not None,
        attributes=attributes,
        schema_version=env.schema_version,
        source_system_id=raw.source_system_id,
        source_event_id=raw.source_event_id,
        bag_reference=env.bag_reference,
        flight_reference=env.flight_reference,
    )
    session.add(canonical)

    if env.event_type in BAG_SCOPED_EVENTS and journey is not None:
        changes = await project_journey(session, journey, get_clock().now())
        await audit.audit(
            session,
            actor_type=ActorType.SYSTEM,
            actor_id="journey-projector",
            action="JOURNEY_PROJECTED",
            entity_type="BagJourney",
            entity_id=str(journey.id),
            after={
                "status": journey.journey_status,
                "data_quality": journey.data_quality,
                "quality_flags": journey.quality_flags,
                "trigger_event": env.event_type,
                "changes": changes,
            },
            correlation_id=env.correlation_id,
        )
        from bagflow.contracts.enums import AssessmentTrigger
        from bagflow.modules.cases.engine import verify_on_event
        from bagflow.modules.risk.service import assess_journey

        await assess_journey(session, journey, AssessmentTrigger.NEW_EVENT)
        # authoritative evidence resolves any open case on this journey
        # (doc 07 §2 — verification is event-driven, never a button click)
        if env.event_type in (
            EventType.BAG_LOADING_CONFIRMED,
            EventType.BAG_RECOVERY_CONFIRMED,
            EventType.BAG_CONNECTION_MISSED,
        ):
            await verify_on_event(session, journey, canonical)
    elif env.event_type.name.startswith("FLIGHT_") and flight is not None:
        await _apply_flight_event(session, env, flight)
        from bagflow.contracts.enums import AssessmentTrigger
        from bagflow.modules.risk.service import assess_flight_journeys

        await assess_flight_journeys(session, flight, AssessmentTrigger.FLIGHT_UPDATE)
    elif env.event_type.name.startswith("HANDLING_TASK_"):
        from bagflow.modules.cases.engine import mirror_handler_task

        await mirror_handler_task(session, env)

    raw.processed_at = get_clock().now()
    await session.flush()
    await broker.publish(
        TOPIC_CANONICAL,
        key=str(canonical.station_id),
        payload={
            "canonical_event_id": str(canonical.id),
            "bag_journey_id": str(canonical.bag_journey_id) if canonical.bag_journey_id else None,
            "event_type": canonical.event_type.value,
        },
        headers={"correlation_id": env.correlation_id or ""},
    )
    log.debug(
        "canonical event persisted",
        extra={"event_id": str(canonical.id), "source_id": str(raw.source_system_id)},
    )
    return canonical


async def _resolve_flight(session: AsyncSession, env: EventEnvelope) -> Flight | None:
    if not env.flight_reference:
        return None
    lo, hi = env.event_time - _FLIGHT_WINDOW, env.event_time + _FLIGHT_WINDOW
    candidates = (
        await session.execute(
            sa.select(Flight)
            .where(Flight.flight_number == env.flight_reference)
            .where(Flight.scheduled_departure_at.between(lo, hi))
        )
    ).scalars().all()
    if not candidates:
        return None
    return min(
        candidates, key=lambda f: abs((f.scheduled_departure_at - env.event_time).total_seconds())
    )


async def _resolve_supersede(session: AsyncSession, env: EventEnvelope) -> object:
    target = env.attributes.get("supersedes")
    if not target:
        return None
    prev = (
        await session.execute(
            sa.select(CanonicalEvent)
            .join(RawEvent, CanonicalEvent.raw_event_id == RawEvent.id)
            .where(
                RawEvent.source_system_id
                == (await _source_id_by_name(session, env.source.system)),
                RawEvent.source_event_id == target,
            )
        )
    ).scalar_one_or_none()
    return prev.id if prev else None


async def _source_id_by_name(session: AsyncSession, name: str):
    from bagflow.modules.integrations.models import SourceSystem

    return (
        await session.execute(
            sa.select(SourceSystem.id).where(SourceSystem.name == name)
        )
    ).scalar_one()


async def _resolve_bag(
    session: AsyncSession, env: EventEnvelope, station: Station, flags: list[str]
) -> Bag | None:
    if not env.bag_reference:
        return None
    bag = (
        await session.execute(
            sa.select(Bag).where(Bag.bag_tag_reference == env.bag_reference)
        )
    ).scalar_one_or_none()
    if bag is None:
        bag = Bag(
            bag_tag_reference=env.bag_reference,
            journey_reference=env.journey_reference,
            origin_station_id=None,
            final_destination=None,
        )
        session.add(bag)
        await session.flush()
        if env.event_type not in _JOURNEY_START:
            flags.append("UNRESOLVED_BAG")
    return bag


async def _resolve_journey(
    session: AsyncSession,
    env: EventEnvelope,
    station: Station,
    flight: Flight | None,
    bag: Bag | None,
) -> BagJourney | None:
    if bag is None:
        return None

    def leg_for(event_type: EventType) -> str | None:
        if event_type in _INBOUND_CLASS:
            return "inbound"
        if event_type in _OUTBOUND_CLASS:
            return "outbound"
        return None

    def transfer_station_id(leg: str | None) -> object:
        """The station where the two legs meet — not necessarily the
        station that reported this event (e.g. BAG_ACCEPTED at origin)."""
        if flight is None:
            return station.id
        if leg == "inbound":
            return flight.destination_station_id
        if leg == "outbound":
            return flight.origin_station_id
        return station.id

    leg = leg_for(env.event_type)
    transfer_id = transfer_station_id(leg)

    existing = (
        await session.execute(
            sa.select(BagJourney).where(BagJourney.bag_id == bag.id)
        )
    ).scalars().all()
    if existing:
        journey = existing[0]
        if flight is not None:
            if (
                leg == "inbound"
                and journey.inbound_flight_id is None
                and flight.destination_station_id == journey.transfer_station_id
            ):
                journey.inbound_flight_id = flight.id
            elif (
                leg == "outbound"
                and journey.outbound_flight_id is None
                and flight.origin_station_id == journey.transfer_station_id
            ):
                journey.outbound_flight_id = flight.id
        return journey

    journey = BagJourney(
        bag_id=bag.id,
        inbound_flight_id=flight.id if leg == "inbound" else None,
        outbound_flight_id=flight.id if leg == "outbound" else None,
        transfer_station_id=transfer_id,
        opened_at=get_clock().now(),
    )
    session.add(journey)
    await session.flush()
    return journey


async def _apply_flight_event(session: AsyncSession, env: EventEnvelope, flight: Flight) -> None:
    """Flight-scoped canonical events update flight context (spec 03 §2)."""
    before = {
        "status": flight.flight_status,
        "estimated_departure_at": str(flight.estimated_departure_at),
    }
    attrs = env.attributes
    if env.event_type == EventType.FLIGHT_DELAY_UPDATED:
        if etd := attrs.get("new_estimated_departure_at"):
            flight.estimated_departure_at = _parse_ts(etd)
        if eta := attrs.get("new_estimated_arrival_at"):
            flight.estimated_arrival_at = _parse_ts(eta)
        flight.flight_status = FlightStatus.DELAYED
    elif env.event_type == EventType.FLIGHT_STATUS_CHANGED:
        if status := attrs.get("new_status"):
            flight.flight_status = FlightStatus(status)
        if dep := attrs.get("actual_departure_at"):
            flight.actual_departure_at = _parse_ts(dep)
        if arr := attrs.get("actual_arrival_at"):
            flight.actual_arrival_at = _parse_ts(arr)
    elif env.event_type == EventType.FLIGHT_CUTOFF_UPDATED:
        if cutoff := attrs.get("baggage_cutoff_at"):
            flight.baggage_cutoff_at = _parse_ts(cutoff)
    # recompute cut-off when ETD moved and no explicit override
    if env.event_type in (EventType.FLIGHT_DELAY_UPDATED,) and flight.estimated_departure_at:
        cfg = (
            await session.execute(
                sa.select(StationProcessConfig).where(
                    StationProcessConfig.station_id == flight.origin_station_id
                )
            )
        ).scalar_one_or_none()
        mins = cfg.bag_cutoff_before_dep_min if cfg else 30
        flight.baggage_cutoff_at = flight.estimated_departure_at - timedelta(minutes=mins)
    flight.version += 1
    await audit.audit(
        session,
        actor_type=ActorType.SOURCE,
        actor_id=env.source.system,
        action="FLIGHT_UPDATED",
        entity_type="Flight",
        entity_id=str(flight.id),
        before=before,
        after={
            "status": flight.flight_status,
            "estimated_departure_at": str(flight.estimated_departure_at),
            "baggage_cutoff_at": str(flight.baggage_cutoff_at),
        },
        correlation_id=env.correlation_id,
    )


def _parse_ts(value: str):
    from datetime import datetime

    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise bad_request("BAD_TIMESTAMP", "timestamps must be timezone-aware")
    return dt
