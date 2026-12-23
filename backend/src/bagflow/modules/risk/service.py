"""Risk assessment pipeline (doc 06): assemble context → RULES_V1 →
append ConnectionAssessment → journey status edge → audit.

Every trigger appends an immutable row; the latest row drives the case
engine (Phase 3) and the read API.
"""

import logging
from datetime import timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.contracts.enums import (
    BAG_SCOPED_EVENTS,
    ActorType,
    AssessmentTrigger,
    CaseStatus,
    Confidence,
    JourneyStatus,
    RiskCategory,
    TaskStatus,
)
from bagflow.modules.cases.models import RecoveryCase, RecoveryTask
from bagflow.modules.flights.models import Flight, StationProcessConfig
from bagflow.modules.journey.milestones import (
    DEFAULT_MILESTONES,
    ObservedEvent,
    project_timeline,
)
from bagflow.modules.journey.models import BagJourney, CanonicalEvent
from bagflow.modules.journey.projector import source_healths
from bagflow.modules.risk.evaluator import (
    DEFAULT_BOUNDARIES,
    EvalInput,
    apply_hysteresis,
    evaluate,
)
from bagflow.modules.risk.models import ConnectionAssessment
from bagflow.shared import audit
from bagflow.shared.clock import get_clock

log = logging.getLogger(__name__)

TERMINAL_JOURNEY_STATUSES = frozenset({
    JourneyStatus.RECOVERED, JourneyStatus.MISSED, JourneyStatus.CLOSED,
})
ACTIVE_TASK_STATUSES = frozenset({
    TaskStatus.ASSIGNED, TaskStatus.ACKNOWLEDGED, TaskStatus.IN_PROGRESS,
})
# journeys further out than this aren't worth a TIME_TICK evaluation
TICK_HORIZON_MIN = 120


async def assess_journey(
    session: AsyncSession,
    journey: BagJourney,
    trigger: AssessmentTrigger,
) -> ConnectionAssessment | None:
    """Evaluate one journey and append the assessment. No-op on terminal
    journeys — their outcome is already decided by evidence."""
    if journey.journey_status in TERMINAL_JOURNEY_STATUSES:
        return None

    now = get_clock().now()
    inp = await _build_input(session, journey, now)
    result = evaluate(inp)

    prev = await _latest_assessment(session, journey.id)
    category = apply_hysteresis(
        result.category, result.score,
        (prev.risk_category, prev.risk_score) if prev else None,
        inp.boundaries, inp.hysteresis,
    )

    assessment = ConnectionAssessment(
        bag_journey_id=journey.id,
        risk_score=result.score,
        risk_category=category,
        data_confidence=result.data_confidence,
        contributing_factors=[f.to_dict() for f in result.factors],
        review_deadline_at=result.review_deadline_at,
        assessed_at=now,
        trigger=trigger,
    )
    session.add(assessment)
    from bagflow.shared import metrics

    metrics.ASSESSMENTS_APPENDED.inc()
    await session.flush()  # assessment.id must exist before case linkage
    _apply_journey_edge(session, journey, category)
    from bagflow.modules.cases.engine import on_assessment

    await on_assessment(session, journey, assessment)
    await audit.audit(
        session,
        actor_type=ActorType.RULE,
        actor_id="rules-v1",
        action="RISK_ASSESSED",
        entity_type="BagJourney",
        entity_id=str(journey.id),
        after={
            "assessment_id": str(assessment.id),
            "trigger": trigger.value,
            "score": result.score,
            "category": category.value,
            "confidence": result.data_confidence,
            "factors": [f.code for f in result.factors],
        },
    )
    return assessment


async def assess_flight_journeys(
    session: AsyncSession, flight: Flight, trigger: AssessmentTrigger
) -> int:
    """Re-evaluate every live journey riding on a flight (delay/cutoff
    changes shift every connection)."""
    journeys = (
        await session.execute(
            sa.select(BagJourney).where(
                sa.or_(
                    BagJourney.inbound_flight_id == flight.id,
                    BagJourney.outbound_flight_id == flight.id,
                ),
                BagJourney.journey_status.notin_(list(TERMINAL_JOURNEY_STATUSES)),
            )
        )
    ).scalars().all()
    for journey in journeys:
        await assess_journey(session, journey, trigger)
    return len(journeys)


async def tick_assessments(session: AsyncSession) -> int:
    """TIME_TICK sweep (doc 06 §1): re-evaluate live journeys approaching
    their cut-off so time-driven factors (R1, R2, R7) move without new
    events."""
    now = get_clock().now()
    horizon = now + timedelta(minutes=TICK_HORIZON_MIN)
    journeys = (
        await session.execute(
            sa.select(BagJourney)
            .join(Flight, BagJourney.outbound_flight_id == Flight.id)
            .where(
                BagJourney.journey_status.notin_(list(TERMINAL_JOURNEY_STATUSES)),
                Flight.baggage_cutoff_at.is_not(None),
                Flight.baggage_cutoff_at <= horizon,
            )
        )
    ).scalars().all()
    for journey in journeys:
        await assess_journey(session, journey, AssessmentTrigger.TIME_TICK)
    return len(journeys)


async def _build_input(
    session: AsyncSession, journey: BagJourney, now
) -> EvalInput:
    events = (
        await session.execute(
            sa.select(CanonicalEvent)
            .where(CanonicalEvent.bag_journey_id == journey.id)
            .order_by(CanonicalEvent.event_time, CanonicalEvent.ingested_at)
        )
    ).scalars().all()

    cfg = (
        await session.execute(
            sa.select(StationProcessConfig).where(
                StationProcessConfig.station_id == journey.transfer_station_id
            )
        )
    ).scalar_one_or_none()

    inbound = (
        await session.get(Flight, journey.inbound_flight_id)
        if journey.inbound_flight_id else None
    )
    outbound = (
        await session.get(Flight, journey.outbound_flight_id)
        if journey.outbound_flight_id else None
    )

    superseded = {e.supersedes_event_id for e in events if e.supersedes_event_id}
    observed = [
        ObservedEvent(
            id=str(e.id), event_type=e.event_type, event_time=e.event_time,
            confidence=e.confidence.value, superseded=e.id in superseded,
        )
        for e in events
        if e.event_type in BAG_SCOPED_EVENTS
    ]
    template = (
        (cfg.transfer_milestone_windows or {}).get("milestones") if cfg else None
    ) or DEFAULT_MILESTONES
    inbound_arrival = _inbound_arrival(inbound)
    cutoff = outbound.baggage_cutoff_at if outbound else None
    timeline = project_timeline(
        template, observed, inbound_arrival=inbound_arrival, cutoff=cutoff, now=now
    )

    thresholds = (cfg.risk_thresholds or {}) if cfg else {}
    median = thresholds.get("median_transfer_min") or (
        cfg.min_connection_time_min if cfg else None
    )
    source_ids = {e.source_system_id for e in events}
    all_healths = await source_healths(session)
    journey_healths = {
        name: h
        for sid, name in await _source_names(session, source_ids)
        if (h := all_healths.get(sid)) is not None
    }

    return EvalInput(
        now=now,
        journey_status=journey.journey_status.value,
        data_quality=journey.data_quality,
        quality_flags=journey.quality_flags or [],
        milestones=timeline.milestones,
        has_confirmed_events=any(
            e.confidence == Confidence.SOURCE_CONFIRMED
            and e.event_type in BAG_SCOPED_EVENTS
            for e in events
        ),
        inbound_landed=inbound_arrival is not None and now > inbound_arrival,
        inbound_delay_min=_inbound_delay_min(inbound),
        time_to_cutoff_min=(
            (cutoff - now).total_seconds() / 60.0 if cutoff else None
        ),
        source_healths=journey_healths,
        has_active_case_task=await _has_active_case_task(session, journey.id),
        median_transfer_min=float(median) if median else None,
        weights=thresholds.get("weights") or {},
        boundaries=thresholds.get("category_boundaries") or dict(DEFAULT_BOUNDARIES),
        min_intervention_min=float(
            thresholds.get("min_intervention_min", 20.0)
        ),
        hysteresis=int(thresholds.get("hysteresis", 5)),
    )


async def _latest_assessment(
    session: AsyncSession, journey_id
) -> ConnectionAssessment | None:
    return (
        await session.execute(
            sa.select(ConnectionAssessment)
            .where(ConnectionAssessment.bag_journey_id == journey_id)
            .order_by(ConnectionAssessment.assessed_at.desc(),
                      ConnectionAssessment.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def _source_names(session: AsyncSession, source_ids) -> list[tuple[str, str]]:
    if not source_ids:
        return []
    from bagflow.modules.integrations.models import SourceSystem

    rows = (
        await session.execute(
            sa.select(SourceSystem.id, SourceSystem.name).where(
                SourceSystem.id.in_(source_ids)
            )
        )
    ).all()
    return [(str(r[0]), r[1]) for r in rows]


async def _has_active_case_task(session: AsyncSession, journey_id) -> bool:
    open_case_statuses = [s for s in CaseStatus if s not in {
        CaseStatus.RECOVERED, CaseStatus.MISSED_CONNECTION,
        CaseStatus.CLOSED, CaseStatus.CANCELLED,
    }]
    return (
        await session.scalar(
            sa.select(RecoveryTask.id)
            .join(RecoveryCase, RecoveryTask.recovery_case_id == RecoveryCase.id)
            .where(
                RecoveryCase.bag_journey_id == journey_id,
                RecoveryCase.status.in_(open_case_statuses),
                RecoveryTask.status.in_(list(ACTIVE_TASK_STATUSES)),
            )
            .limit(1)
        )
    ) is not None


def _inbound_arrival(inbound: Flight | None):
    if inbound is None:
        return None
    return (
        inbound.actual_arrival_at
        or inbound.estimated_arrival_at
        or inbound.scheduled_arrival_at
    )


def _inbound_delay_min(inbound: Flight | None) -> float | None:
    """Positive minutes late vs schedule, using the best known arrival."""
    if inbound is None or inbound.scheduled_arrival_at is None:
        return None
    arrival = inbound.actual_arrival_at or inbound.estimated_arrival_at
    if arrival is None:
        return None
    return (arrival - inbound.scheduled_arrival_at).total_seconds() / 60.0


def _apply_journey_edge(
    session: AsyncSession, journey: BagJourney, category: RiskCategory
) -> None:
    """Risk owns AT_RISK (doc 06 §8): non-terminal journeys go AT_RISK at
    HIGH+, and regress to IN_PROGRESS when evidence resolves below it."""
    if category in (RiskCategory.HIGH, RiskCategory.CRITICAL):
        if journey.journey_status not in TERMINAL_JOURNEY_STATUSES:
            journey.journey_status = JourneyStatus.AT_RISK
    elif journey.journey_status == JourneyStatus.AT_RISK:
        journey.journey_status = JourneyStatus.IN_PROGRESS
