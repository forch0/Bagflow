"""Escalation sweeper (doc 08 §4): the clock-driven transitions.

Runs every 30s in the worker. All five sweeps are idempotent — they
match rows in breach states and move them once.
"""

import logging
from datetime import timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.contracts.enums import (
    TERMINAL_CASE_STATUSES,
    ActorType,
    CasePriority,
    CaseStatus,
    FlightStatus,
    Role,
    TaskStatus,
)
from bagflow.modules.cases.engine import _record
from bagflow.modules.cases.models import RecoveryCase, RecoveryTask
from bagflow.modules.flights.models import Flight
from bagflow.modules.journey.models import BagJourney
from bagflow.modules.system.notifications import notify, recipients_by_role
from bagflow.shared.clock import get_clock

log = logging.getLogger(__name__)

NON_TERMINAL_TASK = [
    TaskStatus.PENDING, TaskStatus.ASSIGNED,
    TaskStatus.ACKNOWLEDGED, TaskStatus.IN_PROGRESS,
]
UNRESOLVED_CASE_STATUSES = [
    s for s in CaseStatus
    if s not in TERMINAL_CASE_STATUSES
]


async def sweep_once(session: AsyncSession) -> dict[str, int]:
    now = get_clock().now()
    counts = {
        "ack_breaches": 0, "due_breaches": 0, "review_breaches": 0,
        "cutoff_bumps": 0, "missed_verifications": 0,
    }
    counts["ack_breaches"] = await _sweep_ack_breaches(session, now)
    counts["due_breaches"] = await _sweep_due_breaches(session, now)
    counts["review_breaches"] = await _sweep_review_deadlines(session, now)
    counts["cutoff_bumps"] = await _sweep_cutoff_bumps(session, now)
    counts["missed_verifications"] = await _sweep_unverified(session, now)
    return counts


async def _sweep_ack_breaches(session: AsyncSession, now) -> int:
    """Tasks ASSIGNED past acknowledge_by_at → ESCALATED + case bump +
    notify the team's supervisor (doc 08 §4.1)."""
    tasks = (
        await session.execute(
            sa.select(RecoveryTask).where(
                RecoveryTask.status == TaskStatus.ASSIGNED,
                RecoveryTask.acknowledge_by_at.is_not(None),
                RecoveryTask.acknowledge_by_at < now,
            )
        )
    ).scalars().all()
    for task in tasks:
        task.status = TaskStatus.ESCALATED
        case = await session.get(RecoveryCase, task.recovery_case_id)
        await _record(
            session, case, ActorType.SYSTEM, "escalation-sweeper",
            "TASK_ACK_BREACH",
            detail={"task_id": str(task.id),
                    "task_type": task.task_type.value,
                    "acknowledge_by_at": str(task.acknowledge_by_at)},
            audit_action="TASK_ESCALATED",
        )
        if case.status not in TERMINAL_CASE_STATUSES | {CaseStatus.ESCALATED}:
            before = case.status.value
            case.status = CaseStatus.ESCALATED
            await _record(
                session, case, ActorType.SYSTEM, "escalation-sweeper",
                "CASE_ESCALATED",
                before={"status": before},
                detail={"reason": "task acknowledgement breached"},
                audit_action="CASE_ESCALATED",
            )
        journey = await session.get(BagJourney, case.bag_journey_id)
        recipients = await recipients_by_role(
            session,
            roles={Role.HANDLER_SUPERVISOR, Role.CONTROLLER},
            station_id=journey.transfer_station_id if journey else None,
        )
        await notify(
            session, kind="task_ack_breach", recipients=recipients,
            payload={
                "case_id": str(case.id), "task_id": str(task.id),
                "task_type": task.task_type.value,
            },
        )
    return len(tasks)


async def _sweep_due_breaches(session: AsyncSession, now) -> int:
    """Incomplete tasks past due_at → ESCALATED + notify controller (§4.2)."""
    tasks = (
        await session.execute(
            sa.select(RecoveryTask).where(
                RecoveryTask.status.in_(NON_TERMINAL_TASK),
                RecoveryTask.due_at.is_not(None),
                RecoveryTask.due_at < now,
            )
        )
    ).scalars().all()
    for task in tasks:
        if task.status == TaskStatus.ESCALATED:
            continue
        task.status = TaskStatus.ESCALATED
        case = await session.get(RecoveryCase, task.recovery_case_id)
        await _record(
            session, case, ActorType.SYSTEM, "escalation-sweeper",
            "TASK_DUE_BREACH",
            detail={"task_id": str(task.id), "due_at": str(task.due_at)},
            audit_action="TASK_ESCALATED",
        )
        journey = await session.get(BagJourney, case.bag_journey_id)
        recipients = await recipients_by_role(
            session, roles={Role.CONTROLLER},
            station_id=journey.transfer_station_id if journey else None,
        )
        await notify(
            session, kind="task_due_breach", recipients=recipients,
            payload={
                "case_id": str(case.id), "task_id": str(task.id),
                "task_type": task.task_type.value,
            },
        )
    return len(tasks)


async def _sweep_review_deadlines(session: AsyncSession, now) -> int:
    """Cases past review_deadline_at still OPEN → escalate + notify (§4.3)."""
    cases = (
        await session.execute(
            sa.select(RecoveryCase).where(
                RecoveryCase.status == CaseStatus.OPEN,
                RecoveryCase.review_deadline_at.is_not(None),
                RecoveryCase.review_deadline_at < now,
            )
        )
    ).scalars().all()
    for case in cases:
        case.status = CaseStatus.ESCALATED
        await _record(
            session, case, ActorType.SYSTEM, "escalation-sweeper",
            "CASE_ESCALATED",
            before={"status": CaseStatus.OPEN.value},
            detail={"reason": "review deadline breached unacknowledged"},
            audit_action="CASE_ESCALATED",
        )
        journey = await session.get(BagJourney, case.bag_journey_id)
        recipients = await recipients_by_role(
            session, roles={Role.CONTROLLER},
            station_id=journey.transfer_station_id if journey else None,
        )
        await notify(
            session, kind="case_review_breach", recipients=recipients,
            payload={"case_id": str(case.id), "case_number": case.case_number},
        )
    return len(cases)


async def _sweep_cutoff_bumps(session: AsyncSession, now) -> int:
    """Unresolved cases within 15m of cut-off → P1 bump + broadcast (§4.4)."""
    horizon = now + timedelta(minutes=15)
    rows = (
        await session.execute(
            sa.select(RecoveryCase, Flight)
            .join(BagJourney, RecoveryCase.bag_journey_id == BagJourney.id)
            .join(Flight, BagJourney.outbound_flight_id == Flight.id)
            .where(
                RecoveryCase.status.in_(UNRESOLVED_CASE_STATUSES),
                RecoveryCase.priority != CasePriority.P1_CRITICAL,
                Flight.baggage_cutoff_at.is_not(None),
                Flight.baggage_cutoff_at <= horizon,
            )
        )
    ).all()
    for case, flight in rows:
        before = case.priority.value
        case.priority = CasePriority.P1_CRITICAL
        await _record(
            session, case, ActorType.SYSTEM, "escalation-sweeper",
            "CASE_REPRIORITISED",
            detail={
                "reason": "within 15m of baggage cut-off",
                "priority": case.priority.value,
                "cutoff": str(flight.baggage_cutoff_at),
            },
            audit_action="CASE_REPRIORITISED",
        )
        journey = await session.get(BagJourney, case.bag_journey_id)
        recipients = await recipients_by_role(
            session,
            roles={Role.CONTROLLER, Role.HANDLER_SUPERVISOR},
            station_id=journey.transfer_station_id if journey else None,
        )
        await notify(
            session, kind="case_p1_bump", recipients=recipients,
            payload={
                "case_id": str(case.id), "case_number": case.case_number,
                "previous_priority": before,
            },
        )
    return len(rows)


async def _sweep_unverified(session: AsyncSession, now) -> int:
    """AWAITING_VERIFICATION cases whose flight DEPARTED without evidence
    → MISSED_CONNECTION (§4.5)."""
    rows = (
        await session.execute(
            sa.select(RecoveryCase, Flight)
            .join(BagJourney, RecoveryCase.bag_journey_id == BagJourney.id)
            .join(Flight, BagJourney.outbound_flight_id == Flight.id)
            .where(
                RecoveryCase.status == CaseStatus.AWAITING_VERIFICATION,
                sa.or_(
                    Flight.flight_status == FlightStatus.DEPARTED,
                    Flight.actual_departure_at.is_not(None),
                ),
            )
        )
    ).all()
    from bagflow.contracts.enums import ResolutionCode

    n = 0
    for case, _flight in rows:
        case.status = CaseStatus.MISSED_CONNECTION
        case.resolution_code = ResolutionCode.MISSED_CONNECTION
        case.resolved_at = now
        from bagflow.modules.cases.engine import cancel_open_tasks

        await cancel_open_tasks(session, case, "escalation-sweeper")
        await _record(
            session, case, ActorType.SYSTEM, "escalation-sweeper",
            "CASE_VERIFIED",
            detail={
                "resolution_code": ResolutionCode.MISSED_CONNECTION.value,
                "reason": "flight departed without loading evidence",
            },
            audit_action="CASE_VERIFIED",
        )
        n += 1
    return n
