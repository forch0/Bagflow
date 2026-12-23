"""Operational analytics (doc 12): on-demand read models over
canonical_event / journey / case / task. Every response carries
`data_coverage` — analytics without coverage is misleading.

Governing rule: never attribute fault to a team solely because its scan
was the last recorded.
"""

import statistics
import uuid as _uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.contracts.enums import (
    TERMINAL_CASE_STATUSES,
    CaseStatus,
    Confidence,
    EventType,
    JourneyStatus,
    ResolutionCode,
    RiskCategory,
    TaskStatus,
    ValidationStatus,
)
from bagflow.modules.cases.models import RecoveryCase, RecoveryTask
from bagflow.modules.ingestion.models import RawEvent
from bagflow.modules.integrations.models import SourceSystem
from bagflow.modules.journey.models import BagJourney, CanonicalEvent
from bagflow.modules.risk.models import ConnectionAssessment

HIGH_PLUS = [RiskCategory.HIGH, RiskCategory.CRITICAL]
LOAD_CONFIRMED = [EventType.BAG_LOADING_CONFIRMED, EventType.BAG_RECOVERY_CONFIRMED]
LAG_THRESHOLD_S = 900


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 2) if values else None


def _pct(num: int | float, den: int | float) -> float | None:
    return round(num / den * 100.0, 2) if den else None


async def _coverage(
    session: AsyncSession, start: datetime | None, end: datetime | None
) -> dict:
    """Doc 12 §6: sources included, freshness bounds, event counts."""
    q = sa.select(
        sa.func.count().label("n"),
        sa.func.min(RawEvent.received_at),
        sa.func.max(RawEvent.received_at),
    ).select_from(RawEvent)
    if start:
        q = q.where(RawEvent.received_at >= start)
    if end:
        q = q.where(RawEvent.received_at <= end)
    n, lo, hi = (await session.execute(q)).one()
    sources = (
        await session.execute(
            sa.select(sa.func.count(sa.distinct(RawEvent.source_system_id)))
        )
    ).scalar_one()
    return {
        "events_received": n,
        "sources_included": sources,
        "earliest_received_at": lo,
        "latest_received_at": hi,
        "window": {"from": start, "to": end},
    }


def _journey_scope(q, station_ids):
    if station_ids is not None:
        q = q.where(BagJourney.transfer_station_id.in_(list(station_ids)))
    return q


async def transfer_performance(
    session: AsyncSession,
    *,
    start: datetime | None,
    end: datetime | None,
    station_ids: set | None,
    flight_id: _uuid.UUID | None,
) -> dict:
    """Doc 12 §1."""
    q = sa.select(BagJourney)
    if start:
        q = q.where(BagJourney.opened_at >= start)
    if end:
        q = q.where(BagJourney.opened_at <= end)
    if flight_id:
        q = q.where(BagJourney.outbound_flight_id == flight_id)
    q = _journey_scope(q, station_ids)
    journeys = (await session.execute(q)).scalars().all()

    total = len(journeys)
    closed = [j for j in journeys if j.journey_status in (
        JourneyStatus.RECOVERED, JourneyStatus.MISSED
    )]
    recovered = sum(1 for j in closed if j.journey_status == JourneyStatus.RECOVERED)
    missed = sum(1 for j in closed if j.journey_status == JourneyStatus.MISSED)
    journey_ids = [j.id for j in journeys]

    flagged = 0
    loaded_on_time = 0
    if journey_ids:
        flagged = (
            await session.execute(
                sa.select(sa.func.count(sa.distinct(
                    ConnectionAssessment.bag_journey_id
                ))).where(
                    ConnectionAssessment.bag_journey_id.in_(journey_ids),
                    ConnectionAssessment.risk_category.in_(HIGH_PLUS),
                )
            )
        ).scalar_one()
        confirmed_events = (
            await session.execute(
                sa.select(CanonicalEvent).where(
                    CanonicalEvent.bag_journey_id.in_(journey_ids),
                    CanonicalEvent.event_type.in_(LOAD_CONFIRMED),
                )
            )
        ).scalars().all()
        from bagflow.modules.flights.models import Flight

        for ev in confirmed_events:
            journey = next(j for j in journeys if j.id == ev.bag_journey_id)
            if journey.outbound_flight_id:
                outbound = await session.get(Flight, journey.outbound_flight_id)
                if outbound and outbound.baggage_cutoff_at and (
                    ev.event_time <= outbound.baggage_cutoff_at
                ):
                    loaded_on_time += 1

    return {
        "metrics": {
            "transfer_bags_total": total,
            "journeys_closed": len(closed),
            "connection_success_rate": _pct(recovered, len(closed)),
            "missed_connection_rate": _pct(missed, len(closed)),
            "flagged_at_risk_rate": _pct(flagged, total),
            "bags_loaded_on_time": loaded_on_time,
            "bags_loaded_on_time_pct": _pct(loaded_on_time, total),
        },
        "data_coverage": await _coverage(session, start, end),
    }


async def recovery_performance(
    session: AsyncSession,
    *,
    start: datetime | None,
    end: datetime | None,
    station_ids: set | None,
) -> dict:
    """Doc 12 §2."""
    q = (
        sa.select(RecoveryCase, BagJourney)
        .join(BagJourney, RecoveryCase.bag_journey_id == BagJourney.id)
    )
    if start:
        q = q.where(RecoveryCase.opened_at >= start)
    if end:
        q = q.where(RecoveryCase.opened_at <= end)
    q = _journey_scope(q, station_ids)
    rows = (await session.execute(q)).all()

    detect_to_open: list[float] = []
    open_to_ack: list[float] = []
    open_to_resolve: list[float] = []
    by_code: dict[str, list[float]] = {}
    acked_in_target = 0
    acked_total = 0
    intervened_recovered = 0
    intervened_total = 0
    unresolved_at_cutoff = 0
    cutoff_known = 0

    task_counts = dict(
        (await session.execute(
            sa.select(
                RecoveryTask.recovery_case_id, sa.func.count()
            ).where(RecoveryTask.status == TaskStatus.COMPLETED)
            .group_by(RecoveryTask.recovery_case_id)
        )).all()
    )

    for case, journey in rows:
        # first HIGH+ assessment = detection moment
        first_high = (
            await session.execute(
                sa.select(sa.func.min(ConnectionAssessment.assessed_at)).where(
                    ConnectionAssessment.bag_journey_id == case.bag_journey_id,
                    ConnectionAssessment.risk_category.in_(HIGH_PLUS),
                )
            )
        ).scalar_one()
        if first_high:
            detect_to_open.append(
                (case.opened_at - first_high).total_seconds() / 60
            )
        if case.acknowledged_at:
            acked_total += 1
            open_to_ack.append(
                (case.acknowledged_at - case.opened_at).total_seconds() / 60
            )
            earliest_task_ack = (
                await session.execute(
                    sa.select(sa.func.min(RecoveryTask.acknowledge_by_at)).where(
                        RecoveryTask.recovery_case_id == case.id
                    )
                )
            ).scalar_one()
            if earliest_task_ack and case.acknowledged_at <= earliest_task_ack:
                acked_in_target += 1
        if case.resolved_at:
            mins = (case.resolved_at - case.opened_at).total_seconds() / 60
            open_to_resolve.append(mins)
            code = case.resolution_code.value if case.resolution_code else "?"
            by_code.setdefault(code, []).append(mins)
        if task_counts.get(case.id):
            intervened_total += 1
            if case.status == CaseStatus.RECOVERED:
                intervened_recovered += 1
        from bagflow.modules.flights.models import Flight

        if journey.outbound_flight_id:
            outbound = await session.get(Flight, journey.outbound_flight_id)
            if outbound and outbound.baggage_cutoff_at:
                cutoff_known += 1
                if case.resolved_at is None or case.resolved_at > outbound.baggage_cutoff_at:
                    if case.status not in TERMINAL_CASE_STATUSES or (
                        case.resolved_at and case.resolved_at > outbound.baggage_cutoff_at
                    ):
                        unresolved_at_cutoff += 1

    return {
        "metrics": {
            "cases_total": len(rows),
            "time_detect_to_open_min_median": _median(detect_to_open),
            "time_open_to_ack_min_median": _median(open_to_ack),
            "time_to_resolution_min_median": _median(open_to_resolve),
            "time_to_resolution_by_code": {
                code: _median(v) for code, v in by_code.items()
            },
            "ack_within_target_pct": _pct(acked_in_target, acked_total),
            "recovery_rate_intervened": _pct(intervened_recovered, intervened_total),
            "unresolved_at_cutoff_pct": _pct(unresolved_at_cutoff, cutoff_known),
        },
        "data_coverage": await _coverage(session, start, end),
    }


async def event_quality(
    session: AsyncSession,
    *,
    start: datetime | None,
    end: datetime | None,
) -> dict:
    """Doc 12 §3."""
    raw_q = sa.select(RawEvent)
    if start:
        raw_q = raw_q.where(RawEvent.received_at >= start)
    if end:
        raw_q = raw_q.where(RawEvent.received_at <= end)
    raws = (await session.execute(raw_q)).scalars().all()
    received = len(raws)
    quarantined = [r for r in raws if r.validation_status == ValidationStatus.QUARANTINED]
    quarantine_by_reason: dict[str, int] = {}
    for r in quarantined:
        key = r.quarantine_reason.value if r.quarantine_reason else "?"
        quarantine_by_reason[key] = quarantine_by_reason.get(key, 0) + 1

    can_q = sa.select(CanonicalEvent)
    if start:
        can_q = can_q.where(CanonicalEvent.ingested_at >= start)
    if end:
        can_q = can_q.where(CanonicalEvent.ingested_at <= end)
    canonical = (await session.execute(can_q)).scalars().all()

    duplicates = sum(
        1 for c in canonical
        if (c.attributes or {}).get("quality_flags")
        and "DUPLICATE_EVENT" in c.attributes["quality_flags"]
    )
    delayed = sum(
        1 for c in canonical
        if c.ingested_at and c.event_time
        and (c.ingested_at - c.event_time).total_seconds() > LAG_THRESHOLD_S
    )

    # milestone completeness: confirmed milestones / expected
    expected = len(
        [c for c in canonical if c.event_type in BAG_SCOPED_TRANSFER]
    )

    # per-source availability proxy: observed active minutes share
    sources = (
        (await session.execute(sa.select(SourceSystem))).scalars().all()
    )
    availability = []
    for src in sources:
        n = (
            await session.execute(
                sa.select(sa.func.count()).select_from(RawEvent).where(
                    RawEvent.source_system_id == src.id
                )
            )
        ).scalar_one()
        availability.append({
            "source": src.name,
            "events": n,
            "last_event_at": src.last_event_at,
        })

    return {
        "metrics": {
            "events_received": received,
            "events_quarantined": len(quarantined),
            "quarantine_rate": _pct(len(quarantined), received),
            "quarantine_by_reason": quarantine_by_reason,
            "canonical_events": len(canonical),
            "duplicate_event_rate": _pct(duplicates, len(canonical)),
            "delayed_event_rate": _pct(delayed, len(canonical)),
            "milestone_events": expected,
            "low_confidence_events": sum(
                1 for c in canonical
                if c.confidence in (Confidence.UNKNOWN, Confidence.INFERRED)
            ),
            "sources": availability,
        },
        "data_coverage": await _coverage(session, start, end),
    }


BAG_SCOPED_TRANSFER = [
    EventType.BAG_UNLOADED,
    EventType.BAG_TRANSFER_DELIVERED,
    EventType.BAG_TRANSFER_RECEIVED,
    EventType.BAG_SORTED,
    EventType.BAG_SENT_TO_LOADING,
    EventType.BAG_LOADING_CONFIRMED,
]


async def risk_performance(
    session: AsyncSession,
    *,
    start: datetime | None,
    end: datetime | None,
    station_ids: set | None,
) -> dict:
    """Doc 12 §4 — only against verified outcomes, never inferred."""
    q = (
        sa.select(RecoveryCase, BagJourney)
        .join(BagJourney, RecoveryCase.bag_journey_id == BagJourney.id)
    )
    if start:
        q = q.where(RecoveryCase.opened_at >= start)
    if end:
        q = q.where(RecoveryCase.opened_at <= end)
    q = _journey_scope(q, station_ids)
    rows = (await session.execute(q)).all()

    opened = len(rows)
    adverse = sum(
        1 for c, _ in rows
        if c.resolution_code in (
            ResolutionCode.MISSED_CONNECTION,
            ResolutionCode.ALTERNATIVE_RECOVERY,
        )
    )
    false_alarms = [
        c for c, _ in rows
        if c.resolution_code == ResolutionCode.FALSE_ALARM
    ]
    false_positive_minutes = 0.0
    for c in false_alarms:
        tasks = (
            await session.execute(
                sa.select(RecoveryTask).where(
                    RecoveryTask.recovery_case_id == c.id,
                    RecoveryTask.status == TaskStatus.COMPLETED,
                    RecoveryTask.completed_at.is_not(None),
                )
            )
        ).scalars().all()
        for t in tasks:
            if t.created_at and t.completed_at:
                false_positive_minutes += (
                    (t.completed_at - t.created_at).total_seconds() / 60
                )

    # recall: missed journeys that had a case / all missed journeys
    missed_q = sa.select(BagJourney).where(
        BagJourney.journey_status == JourneyStatus.MISSED
    )
    missed_q = _journey_scope(missed_q, station_ids)
    missed_journeys = (await session.execute(missed_q)).scalars().all()
    missed_ids = {j.id for j in missed_journeys}
    missed_with_case = sum(
        1 for _, j in rows if j.id in missed_ids
    )

    # lead time on recovered bags: cutoff − first HIGH assessed_at
    lead_times: list[float] = []
    from bagflow.modules.flights.models import Flight

    for case, journey in rows:
        if case.resolution_code != ResolutionCode.LOADED_ON_FLIGHT:
            continue
        first_high = (
            await session.execute(
                sa.select(sa.func.min(ConnectionAssessment.assessed_at)).where(
                    ConnectionAssessment.bag_journey_id == journey.id,
                    ConnectionAssessment.risk_category.in_(HIGH_PLUS),
                )
            )
        ).scalar_one()
        if first_high and journey.outbound_flight_id:
            outbound = await session.get(Flight, journey.outbound_flight_id)
            if outbound and outbound.baggage_cutoff_at:
                lead_times.append(
                    (outbound.baggage_cutoff_at - first_high).total_seconds() / 60
                )

    return {
        "metrics": {
            "cases_opened": opened,
            "verified_adverse_outcomes": adverse,
            "alert_precision": _pct(adverse, opened),
            "missed_journeys": len(missed_journeys),
            "missed_with_case": missed_with_case,
            "alert_recall": _pct(missed_with_case, len(missed_journeys)),
            "false_alarms": len(false_alarms),
            "false_positive_task_minutes": round(false_positive_minutes, 2),
            "lead_time_min_median": _median(lead_times),
        },
        "data_coverage": await _coverage(session, start, end),
    }


async def handoff_latency(
    session: AsyncSession,
    *,
    start: datetime | None,
    end: datetime | None,
    station_ids: set | None,
    period: str = "day",
) -> dict:
    """Doc 12 §5 — time between consecutive milestone events, aggregated
    by transfer station × stage × period. Buckets by the *completing*
    event's event_time. Superseded events are excluded."""
    q = sa.select(BagJourney)
    if start:
        q = q.where(BagJourney.opened_at >= start)
    if end:
        q = q.where(BagJourney.opened_at <= end)
    q = _journey_scope(q, station_ids)
    journeys = (await session.execute(q)).scalars().all()
    journey_by_id = {j.id: j for j in journeys}

    events: list[CanonicalEvent] = []
    if journey_by_id:
        events = (
            await session.execute(
                sa.select(CanonicalEvent)
                .where(
                    CanonicalEvent.bag_journey_id.in_(journey_by_id),
                    CanonicalEvent.event_type.in_(BAG_SCOPED_TRANSFER),
                )
                .order_by(CanonicalEvent.event_time)
            )
        ).scalars().all()

    superseded_ids = {
        e.supersedes_event_id for e in events if e.supersedes_event_id
    }
    order_idx = {t: i for i, t in enumerate(BAG_SCOPED_TRANSFER)}
    samples: dict[tuple, list[float]] = {}
    by_journey: dict[_uuid.UUID, dict[EventType, CanonicalEvent]] = {}
    for e in events:
        if e.id in superseded_ids:
            continue
        by_journey.setdefault(e.bag_journey_id, {}).setdefault(e.event_type, e)

    for jid, seen in by_journey.items():
        present = sorted(seen.values(), key=lambda e: order_idx[e.event_type])
        for earlier, later in zip(present, present[1:], strict=False):
            stage = f"{earlier.event_type.value}->{later.event_type.value}"
            period_key = _period_bucket(later.event_time, period)
            key = (journey_by_id[jid].transfer_station_id, stage, period_key)
            samples.setdefault(key, []).append(
                (later.event_time - earlier.event_time).total_seconds() / 60
            )

    items = [
        {
            "station_id": str(station_id),
            "stage": stage,
            "period": period_key,
            "samples": len(values),
            "median_min": _median(values),
            "mean_min": round(statistics.fmean(values), 2),
            "max_min": round(max(values), 2),
        }
        for (station_id, stage, period_key), values in sorted(
            samples.items(), key=lambda kv: (str(kv[0][0]), kv[0][1], kv[0][2])
        )
    ]
    return {"items": items, "data_coverage": await _coverage(session, start, end)}


def _period_bucket(when: datetime, period: str) -> str:
    if period == "week":
        iso = when.isocalendar()
        return f"{iso.year}-W{iso.week:02d}"
    return when.date().isoformat()
