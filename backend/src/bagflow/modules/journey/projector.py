"""Journey projection (doc 05 §4-6): fold canonical events into journey state.

Order-tolerant: projection re-loads and re-sorts all live events on each
update, so late and out-of-order arrivals converge to the same state.
"""

import logging
from datetime import timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.contracts.enums import (
    BAG_SCOPED_EVENTS,
    JOURNEY_START_EVENTS,
    Confidence,
    DataQuality,
    EntityStatus,
    EventType,
    JourneyStatus,
    MilestoneStatus,
    QualityFlag,
    SourceHealth,
)
from bagflow.modules.flights.models import Flight, StationProcessConfig
from bagflow.modules.integrations.models import SourceSystem
from bagflow.modules.journey.milestones import (
    DEFAULT_MILESTONES,
    ObservedEvent,
    project_timeline,
)
from bagflow.modules.journey.models import BagJourney, CanonicalEvent

log = logging.getLogger(__name__)

LAG_WARN_SECONDS = 900.0


async def project_journey(session: AsyncSession, journey: BagJourney, now) -> list[str]:
    """Recompute journey state from its canonical events. Returns the list
    of changes that should trigger risk re-evaluation."""
    events = (
        await session.execute(
            sa.select(CanonicalEvent)
            .where(CanonicalEvent.bag_journey_id == journey.id)
            .order_by(CanonicalEvent.event_time, CanonicalEvent.ingested_at)
        )
    ).scalars().all()

    # superseded ids are excluded from the live view
    superseded_ids = {e.supersedes_event_id for e in events if e.supersedes_event_id}
    observed = [
        ObservedEvent(
            id=str(e.id),
            event_type=e.event_type,
            event_time=e.event_time,
            confidence=e.confidence.value,
            superseded=e.id in superseded_ids,
        )
        for e in events
        if e.event_type in BAG_SCOPED_EVENTS
    ]

    cfg = (
        await session.execute(
            sa.select(StationProcessConfig).where(
                StationProcessConfig.station_id == journey.transfer_station_id
            )
        )
    ).scalar_one_or_none()
    template = (
        (cfg.transfer_milestone_windows or {}).get("milestones")
        if cfg else None
    ) or DEFAULT_MILESTONES

    inbound = (
        await session.get(Flight, journey.inbound_flight_id)
        if journey.inbound_flight_id else None
    )
    outbound = (
        await session.get(Flight, journey.outbound_flight_id)
        if journey.outbound_flight_id else None
    )
    inbound_arrival = (
        (inbound.actual_arrival_at or inbound.estimated_arrival_at
         or inbound.scheduled_arrival_at)
        if inbound else None
    )
    cutoff = outbound.baggage_cutoff_at if outbound else None

    timeline = project_timeline(
        template, observed, inbound_arrival=inbound_arrival, cutoff=cutoff, now=now
    )

    changes = _apply_timeline(session, journey, timeline)
    _apply_flags(journey, timeline, events, inbound, now)
    _apply_quality(journey, timeline, inbound, now)
    _apply_status(journey, events, outbound, now)
    return changes


def _apply_timeline(session, journey, timeline) -> list[str]:
    import uuid as _uuid

    changes: list[str] = []
    new_last = (
        _uuid.UUID(timeline.last_confirmed_event_id)
        if timeline.last_confirmed_event_id
        else None
    )
    if journey.last_confirmed_event_id != new_last:
        journey.last_confirmed_event_id = new_last
        changes.append("LAST_CONFIRMED_CHANGED")
    if journey.expected_next_event_type != timeline.expected_next:
        journey.expected_next_event_type = timeline.expected_next
        changes.append("EXPECTED_NEXT_CHANGED")
    return changes


def _apply_flags(journey, timeline, events, inbound, now) -> None:
    flags: set[str] = set()
    statuses = [m.status for m in timeline.milestones]
    if MilestoneStatus.OVERDUE in statuses:
        flags.add(QualityFlag.MISSING_TRANSFER_EVENT.value)
    if MilestoneStatus.OUT_OF_ORDER in statuses:
        flags.add(QualityFlag.INCOMPLETE_SEQUENCE.value)
    if MilestoneStatus.CONTRADICTED in statuses:
        flags.add(QualityFlag.CONTRADICTORY_EVENTS.value)
    # lag flags apply to transfer-side events; journey-start manifest feeds
    # are routinely batch-delivered and don't indicate a stale feed; bulk
    # replays/imports are exempt too (delivery lag is expected there)
    if any(
        (e.ingested_at - e.event_time).total_seconds() > LAG_WARN_SECONDS
        and e.event_type not in JOURNEY_START_EVENTS
        and not (e.attributes or {}).get("replay")
        for e in events
    ):
        flags.add(QualityFlag.LATE_ARRIVAL.value)
    journey.quality_flags = sorted(flags)


def _apply_quality(journey, timeline, inbound, now) -> None:
    statuses = [m.status for m in timeline.milestones]
    issues = sum(
        statuses.count(s)
        for s in (MilestoneStatus.OVERDUE, MilestoneStatus.OUT_OF_ORDER,
                  MilestoneStatus.CONTRADICTED)
    )
    landed = inbound is not None and (
        inbound.actual_arrival_at is not None
        or (inbound.estimated_arrival_at and now > inbound.estimated_arrival_at)
        or (inbound.scheduled_arrival_at and now > inbound.scheduled_arrival_at)
    )
    no_confirmed = all(
        m.status != MilestoneStatus.CONFIRMED for m in timeline.milestones
    )
    if issues >= 2 or (landed and no_confirmed):
        journey.data_quality = DataQuality.POOR
    elif issues == 1 or QualityFlag.LATE_ARRIVAL.value in (journey.quality_flags or []):
        journey.data_quality = DataQuality.DEGRADED
    else:
        journey.data_quality = DataQuality.GOOD


def _apply_status(journey, events, outbound, now) -> None:
    """Terminal outcomes derive from authoritative events. AT_RISK is owned
    by the risk engine (Phase 2) — the projector never assigns it."""
    types = {e.event_type for e in events}
    if EventType.BAG_LOADING_CONFIRMED in types:
        _set(journey, JourneyStatus.RECOVERED, now)
    elif EventType.BAG_CONNECTION_MISSED in types:
        _set(journey, JourneyStatus.MISSED, now)
    elif (
        outbound is not None
        and outbound.flight_status.value == "DEPARTED"
        and outbound.baggage_cutoff_at is not None
        and now > outbound.baggage_cutoff_at
    ):
        _set(journey, JourneyStatus.MISSED, now)
    elif journey.journey_status in (JourneyStatus.EXPECTED, JourneyStatus.IN_PROGRESS):
        confirmed = [
            e for e in events
            if e.confidence == Confidence.SOURCE_CONFIRMED
            and e.event_type in BAG_SCOPED_EVENTS
        ]
        journey.journey_status = (
            JourneyStatus.IN_PROGRESS if confirmed else JourneyStatus.EXPECTED
        )


def _set(journey, status: JourneyStatus, now) -> None:
    journey.journey_status = status
    if status in (JourneyStatus.RECOVERED, JourneyStatus.MISSED, JourneyStatus.CLOSED):
        journey.closed_at = journey.closed_at or now


async def source_healths(session: AsyncSession) -> dict[str, str]:
    """Health per source for confidence input (doc 04 §7)."""
    sources = (await session.execute(sa.select(SourceSystem))).scalars().all()
    result: dict[str, str] = {}
    from bagflow.shared.clock import get_clock

    now = get_clock().now()
    for s in sources:
        if s.status != EntityStatus.ACTIVE:
            result[str(s.id)] = SourceHealth.DOWN.value
        elif s.last_event_at is None:
            result[str(s.id)] = SourceHealth.STALE.value
        elif (now - s.last_event_at) > timedelta(minutes=5):
            result[str(s.id)] = SourceHealth.STALE.value
        else:
            result[str(s.id)] = SourceHealth.HEALTHY.value
    return result
