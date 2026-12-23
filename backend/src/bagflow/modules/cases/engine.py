"""Recovery-case engine (doc 07): lifecycle, state machine guards,
playbook task seeding, evidence-verified outcomes.

Non-negotiable invariant: RECOVERED is reachable only via an
authoritative canonical event (BAG_LOADING_CONFIRMED /
BAG_RECOVERY_CONFIRMED) — never a button click.
"""

import logging
import uuid as _uuid
from datetime import timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.contracts.enums import (
    TERMINAL_CASE_STATUSES,
    ActorType,
    CasePriority,
    CaseStatus,
    EventType,
    ResolutionCode,
    RiskCategory,
    TaskStatus,
    TaskType,
    TeamType,
)
from bagflow.modules.cases.models import (
    CaseComment,
    CaseEvent,
    RecoveryCase,
    RecoveryTask,
)
from bagflow.modules.flights.models import Flight, Playbook, StationProcessConfig
from bagflow.modules.identity.models import Team
from bagflow.modules.journey.models import BagJourney, CanonicalEvent
from bagflow.modules.risk.models import ConnectionAssessment
from bagflow.shared import audit, outbox
from bagflow.shared.clock import get_clock
from bagflow.shared.errors import bad_request, conflict, not_found

log = logging.getLogger(__name__)

CASE_OPEN_CATEGORIES = frozenset({RiskCategory.HIGH, RiskCategory.CRITICAL})
VERIFYING_EVENTS = frozenset({
    EventType.BAG_LOADING_CONFIRMED, EventType.BAG_RECOVERY_CONFIRMED,
})
DEFAULT_ACK_MIN = 5
DEFAULT_TASK_DUE_MIN = 30
ESCALATION_P1_WINDOW_MIN = 15


# ---------------------------------------------------------------- state map

_TRANSITIONS: dict[CaseStatus, set[CaseStatus]] = {
    CaseStatus.OPEN: {
        CaseStatus.ACKNOWLEDGED, CaseStatus.INVESTIGATING, CaseStatus.ESCALATED,
        CaseStatus.AWAITING_VERIFICATION, CaseStatus.RECOVERED,
        CaseStatus.MISSED_CONNECTION, CaseStatus.CANCELLED,
    },
    CaseStatus.ACKNOWLEDGED: {
        CaseStatus.INVESTIGATING, CaseStatus.ACTION_REQUIRED, CaseStatus.ESCALATED,
        CaseStatus.AWAITING_VERIFICATION, CaseStatus.RECOVERED,
        CaseStatus.MISSED_CONNECTION, CaseStatus.CANCELLED,
    },
    CaseStatus.INVESTIGATING: {
        CaseStatus.ACTION_REQUIRED, CaseStatus.ESCALATED,
        CaseStatus.AWAITING_VERIFICATION, CaseStatus.RECOVERED,
        CaseStatus.MISSED_CONNECTION, CaseStatus.CANCELLED,
    },
    CaseStatus.ACTION_REQUIRED: {
        CaseStatus.INVESTIGATING, CaseStatus.ESCALATED,
        CaseStatus.AWAITING_VERIFICATION, CaseStatus.RECOVERED,
        CaseStatus.MISSED_CONNECTION, CaseStatus.CANCELLED,
    },
    CaseStatus.ESCALATED: {
        CaseStatus.ACKNOWLEDGED, CaseStatus.INVESTIGATING,
        CaseStatus.AWAITING_VERIFICATION, CaseStatus.RECOVERED,
        CaseStatus.MISSED_CONNECTION, CaseStatus.CANCELLED,
    },
    CaseStatus.AWAITING_VERIFICATION: {
        CaseStatus.RECOVERED, CaseStatus.MISSED_CONNECTION, CaseStatus.CANCELLED,
    },
    CaseStatus.RECOVERED: {CaseStatus.CLOSED},
    CaseStatus.MISSED_CONNECTION: {CaseStatus.CLOSED},
    CaseStatus.CANCELLED: {CaseStatus.CLOSED},
    CaseStatus.CLOSED: set(),
}


def can_transition(case: RecoveryCase, to: CaseStatus) -> bool:
    return to in _TRANSITIONS.get(case.status, set())


# ------------------------------------------------------------------ opening


def priority_for(
    category: RiskCategory, recoverable: bool | None
) -> CasePriority | None:
    """Doc 06 §7: feasibility gates P1 vs P2 — a doomed transfer is a
    different playbook, not a higher priority."""
    rec = recoverable is not False  # unknown counts as recoverable
    if category == RiskCategory.CRITICAL:
        return CasePriority.P1_CRITICAL if rec else CasePriority.P2_HIGH
    if category == RiskCategory.HIGH:
        return CasePriority.P2_HIGH if rec else CasePriority.P3_MEDIUM
    if category == RiskCategory.ELEVATED:
        return CasePriority.P3_MEDIUM
    return None


async def on_assessment(
    session: AsyncSession, journey: BagJourney, assessment: ConnectionAssessment
) -> RecoveryCase | None:
    """Hook after every appended assessment (doc 07 §1): open once per
    journey; reprioritise the open case on subsequent signals."""
    case = await _open_case_for(session, journey.id)
    recoverable = await _recoverable(session, journey, assessment)

    if case is None:
        if assessment.risk_category not in CASE_OPEN_CATEGORIES:
            return None
        return await open_case(
            session, journey, assessment,
            actor_type=ActorType.RULE, actor_id="rules-v1",
            recoverable=recoverable,
        )

    if case.status in TERMINAL_CASE_STATUSES:
        return case
    priority = priority_for(assessment.risk_category, recoverable)
    changed = False
    if priority and priority != case.priority:
        case.priority = priority
        changed = True
    if (
        assessment.review_deadline_at
        and assessment.review_deadline_at != case.review_deadline_at
    ):
        case.review_deadline_at = assessment.review_deadline_at
        changed = True
    if changed:
        await _record(
            session, case, ActorType.RULE, "rules-v1", "CASE_REPRIORITISED",
            detail={
                "assessment_id": str(assessment.id),
                "priority": case.priority.value,
                "review_deadline_at": str(case.review_deadline_at),
            },
        )
    return case


async def open_case(
    session: AsyncSession,
    journey: BagJourney,
    assessment: ConnectionAssessment | None,
    *,
    actor_type: ActorType,
    actor_id: str,
    reason: str | None = None,
    recoverable: bool | None = None,
) -> RecoveryCase:
    """Creation transaction (doc 07 §1): case + event + audit + outbox +
    playbook tasks — all in the caller's session."""
    now = get_clock().now()
    if recoverable is None:
        recoverable = await _recoverable(session, journey, assessment)
    category = assessment.risk_category if assessment else RiskCategory.HIGH
    priority = priority_for(category, recoverable) or CasePriority.P2_HIGH

    case = RecoveryCase(
        case_number=await _next_case_number(session),
        bag_journey_id=journey.id,
        connection_assessment_id=assessment.id if assessment else None,
        priority=priority,
        status=CaseStatus.OPEN,
        review_deadline_at=(
            assessment.review_deadline_at if assessment else None
        ),
        opened_at=now,
    )
    session.add(case)
    from bagflow.shared import metrics

    metrics.CASES_OPENED.inc()
    await session.flush()

    await _record(
        session, case, actor_type, actor_id, "CASE_OPENED",
        detail={
            "assessment_id": str(assessment.id) if assessment else None,
            "risk_category": category.value,
            "priority": priority.value,
            "reason": reason,
        },
        audit_action="CASE_OPENED",
        outbox_payload={
            "case_id": str(case.id),
            "case_number": case.case_number,
            "journey_id": str(journey.id),
            "priority": priority.value,
        },
    )
    await seed_tasks(session, case, journey, recoverable, now)
    return case


async def seed_tasks(
    session: AsyncSession,
    case: RecoveryCase,
    journey: BagJourney,
    recoverable: bool | None,
    now,
) -> list[RecoveryTask]:
    """Playbook task seeding (doc 08 §2): unrecoverable connections get
    the alt-recovery playbook, not the investigation playbook."""
    playbook = await _playbook_for(session, journey.transfer_station_id)
    key = "on_case_open" if recoverable is not False else "on_unrecoverable"
    steps = (playbook.definition.get(key) if playbook else None) or []

    cutoff = await _outbound_cutoff(session, journey)
    created: list[RecoveryTask] = []
    for step in steps:
        team = await _team_for(
            session, journey.transfer_station_id, step.get("team_type")
        )
        task = RecoveryTask(
            recovery_case_id=case.id,
            task_type=TaskType(step["task_type"]),
            playbook_step_ref=step.get("task_type"),
            assigned_team_id=team.id if team else None,
            status=TaskStatus.ASSIGNED if team else TaskStatus.PENDING,
            acknowledge_by_at=now + timedelta(
                minutes=step.get("ack_within_min", DEFAULT_ACK_MIN)
            ),
            due_at=_task_due(step, cutoff, now),
        )
        session.add(task)
        created.append(task)
    await session.flush()
    return created


# --------------------------------------------------------------- commands


async def acknowledge(
    session: AsyncSession, case: RecoveryCase, *, actor_id: str
) -> RecoveryCase:
    _require(case, CaseStatus.ACKNOWLEDGED)
    before = case.status.value
    case.status = CaseStatus.ACKNOWLEDGED
    case.acknowledged_at = get_clock().now()
    await _record(
        session, case, ActorType.USER, actor_id, "CASE_ACKNOWLEDGED",
        before={"status": before}, audit_action="CASE_ACKNOWLEDGED",
    )
    return case


async def assign(
    session: AsyncSession,
    case: RecoveryCase,
    *,
    actor_id: str,
    team_id: _uuid.UUID | None,
    user_id: _uuid.UUID | None,
    reason: str | None,
) -> RecoveryCase:
    if team_id is None and user_id is None:
        raise bad_request("ASSIGN_TARGET", "team_id or user_id required")
    if team_id is not None:
        team = await session.get(Team, team_id)
        if team is None:
            raise not_found("TEAM_NOT_FOUND", f"team {team_id}")
    if not reason:
        raise bad_request("REASON_REQUIRED", "assignment requires a reason")
    case.assigned_team_id = team_id or case.assigned_team_id
    case.assigned_user_id = user_id
    await _record(
        session, case, ActorType.USER, actor_id, "CASE_ASSIGNED",
        detail={
            "team_id": str(team_id) if team_id else None,
            "user_id": str(user_id) if user_id else None,
            "reason": reason,
        },
        audit_action="CASE_ASSIGNED",
    )
    return case


async def escalate(
    session: AsyncSession, case: RecoveryCase, *, actor_type: ActorType,
    actor_id: str, reason: str
) -> RecoveryCase:
    if case.status in TERMINAL_CASE_STATUSES:
        raise conflict("CASE_TERMINAL", f"case is {case.status.value}")
    if case.status == CaseStatus.ESCALATED:
        return case
    before = case.status.value
    case.status = CaseStatus.ESCALATED
    await _record(
        session, case, actor_type, actor_id, "CASE_ESCALATED",
        before={"status": before}, detail={"reason": reason},
        audit_action="CASE_ESCALATED",
    )
    return case


async def resolve(
    session: AsyncSession,
    case: RecoveryCase,
    *,
    actor_id: str,
    resolution_code: ResolutionCode,
    note: str | None,
) -> RecoveryCase:
    """User claims an outcome (doc 07 §2). FALSE_ALARM/CANCELLED close
    immediately; evidence-bound codes park at AWAITING_VERIFICATION."""
    if case.status in TERMINAL_CASE_STATUSES:
        raise conflict("CASE_TERMINAL", f"case is {case.status.value}")
    if resolution_code in (ResolutionCode.FALSE_ALARM, ResolutionCode.CANCELLED):
        case.status = CaseStatus.CANCELLED
        case.resolution_code = resolution_code
        case.resolved_at = get_clock().now()
        await cancel_open_tasks(session, case, actor_id)
        await _record(
            session, case, ActorType.USER, actor_id, "CASE_CANCELLED",
            detail={"resolution_code": resolution_code.value, "note": note},
            audit_action="CASE_CANCELLED",
        )
        return case
    _require(case, CaseStatus.AWAITING_VERIFICATION)
    case.status = CaseStatus.AWAITING_VERIFICATION
    case.resolution_code = resolution_code
    await _record(
        session, case, ActorType.USER, actor_id, "CASE_RESOLUTION_CLAIMED",
        detail={"resolution_code": resolution_code.value, "note": note},
        audit_action="CASE_RESOLUTION_CLAIMED",
    )
    return case


async def verify(
    session: AsyncSession,
    case: RecoveryCase,
    *,
    event: CanonicalEvent,
    actor_id: str,
) -> RecoveryCase:
    """System verification (doc 07 §2, 11 §4): the event must be an
    authoritative confirmation on the case's own journey."""
    if case.status in TERMINAL_CASE_STATUSES:
        raise conflict("CASE_TERMINAL", f"case is {case.status.value}")
    if event.bag_journey_id != case.bag_journey_id:
        raise conflict(
            "EVIDENCE_MISMATCH",
            f"event {event.id} does not belong to journey {case.bag_journey_id}",
        )
    if event.event_type == EventType.BAG_LOADING_CONFIRMED:
        code, status = ResolutionCode.LOADED_ON_FLIGHT, CaseStatus.RECOVERED
    elif event.event_type == EventType.BAG_RECOVERY_CONFIRMED:
        code, status = ResolutionCode.ALTERNATIVE_RECOVERY, CaseStatus.RECOVERED
    elif event.event_type == EventType.BAG_CONNECTION_MISSED:
        code, status = ResolutionCode.MISSED_CONNECTION, CaseStatus.MISSED_CONNECTION
    else:
        raise bad_request(
            "NOT_AUTHORITATIVE",
            f"{event.event_type.value} cannot verify a case — need "
            "BAG_LOADING_CONFIRMED, BAG_RECOVERY_CONFIRMED, or BAG_CONNECTION_MISSED",
        )
    _require(case, status)
    case.status = status
    case.resolution_code = code
    case.resolved_at = get_clock().now()
    case.verification_event_id = event.id
    await cancel_open_tasks(session, case, actor_id)
    await _record(
        session, case, ActorType.SYSTEM, actor_id, "CASE_VERIFIED",
        detail={
            "resolution_code": code.value,
            "verification_event_id": str(event.id),
            "event_type": event.event_type.value,
        },
        audit_action="CASE_VERIFIED",
        outbox_payload={
            "case_id": str(case.id),
            "resolution_code": code.value,
            "verification_event_id": str(event.id),
        },
    )
    return case


async def close(
    session: AsyncSession, case: RecoveryCase, *, actor_id: str
) -> RecoveryCase:
    _require(case, CaseStatus.CLOSED)
    case.status = CaseStatus.CLOSED
    await cancel_open_tasks(session, case, actor_id)
    await _record(
        session, case, ActorType.USER, actor_id, "CASE_CLOSED",
        audit_action="CASE_CLOSED",
    )
    return case


async def comment(
    session: AsyncSession, case: RecoveryCase, *,
    author_user_id: _uuid.UUID, body: str
) -> CaseComment:
    if not body.strip():
        raise bad_request("EMPTY_COMMENT", "comment body required")
    row = CaseComment(
        recovery_case_id=case.id, author_user_id=author_user_id, body=body
    )
    session.add(row)
    await session.flush()
    return row


async def create_task(
    session: AsyncSession,
    case: RecoveryCase,
    *,
    task_type: TaskType,
    team_id: _uuid.UUID | None,
    actor_id: str,
    ack_within_min: int = DEFAULT_ACK_MIN,
    due_min: int = DEFAULT_TASK_DUE_MIN,
) -> RecoveryTask:
    if case.status in TERMINAL_CASE_STATUSES:
        raise conflict("CASE_TERMINAL", f"case is {case.status.value}")
    journey = await session.get(BagJourney, case.bag_journey_id)
    cutoff = await _outbound_cutoff(session, journey) if journey else None
    now = get_clock().now()
    if team_id is not None:
        team = await session.get(Team, team_id)
        if team is None:
            raise not_found("TEAM_NOT_FOUND", f"team {team_id}")
    task = RecoveryTask(
        recovery_case_id=case.id,
        task_type=task_type,
        assigned_team_id=team_id,
        status=TaskStatus.ASSIGNED if team_id else TaskStatus.PENDING,
        acknowledge_by_at=now + timedelta(minutes=ack_within_min),
        due_at=min(
            cutoff, now + timedelta(minutes=due_min)
        ) if cutoff else now + timedelta(minutes=due_min),
    )
    session.add(task)
    await session.flush()
    await _record(
        session, case, ActorType.USER, actor_id, "TASK_CREATED",
        detail={"task_id": str(task.id), "task_type": task_type.value},
        audit_action="TASK_CREATED",
    )
    return task


OPEN_TASK_STATUSES = frozenset({
    TaskStatus.PENDING, TaskStatus.ASSIGNED,
    TaskStatus.ACKNOWLEDGED, TaskStatus.IN_PROGRESS, TaskStatus.ESCALATED,
})


async def cancel_open_tasks(
    session: AsyncSession, case: RecoveryCase, actor_id: str
) -> int:
    """Doc 08 §1: when a case reaches a terminal state its open tasks are
    cancelled — no orphaned work items."""
    tasks = (
        await session.execute(
            sa.select(RecoveryTask).where(
                RecoveryTask.recovery_case_id == case.id,
                RecoveryTask.status.in_(list(OPEN_TASK_STATUSES)),
            )
        )
    ).scalars().all()
    for task in tasks:
        task.status = TaskStatus.CANCELLED
        session.add(CaseEvent(
            recovery_case_id=case.id,
            actor_type=ActorType.SYSTEM,
            actor_id=actor_id,
            event_kind="TASK_CANCELLED",
            detail={"task_id": str(task.id), "task_type": task.task_type.value,
                    "reason": "case resolved"},
        ))
    return len(tasks)


_TASK_FLOW: dict[TaskStatus, set[TaskStatus]] = {
    TaskStatus.PENDING: {TaskStatus.ASSIGNED, TaskStatus.CANCELLED},
    TaskStatus.ASSIGNED: {
        TaskStatus.ACKNOWLEDGED, TaskStatus.ESCALATED, TaskStatus.CANCELLED,
    },
    TaskStatus.ACKNOWLEDGED: {
        TaskStatus.IN_PROGRESS, TaskStatus.ESCALATED, TaskStatus.CANCELLED,
    },
    TaskStatus.IN_PROGRESS: {
        TaskStatus.COMPLETED, TaskStatus.ESCALATED, TaskStatus.CANCELLED,
    },
    TaskStatus.ESCALATED: {
        TaskStatus.ACKNOWLEDGED, TaskStatus.IN_PROGRESS, TaskStatus.CANCELLED,
    },
    TaskStatus.COMPLETED: set(),
    TaskStatus.CANCELLED: set(),
}


async def task_accept(
    session: AsyncSession, task: RecoveryTask, *, actor_id: str
) -> RecoveryTask:
    if TaskStatus.ACKNOWLEDGED not in _TASK_FLOW.get(task.status, set()):
        raise conflict(
            "INVALID_TRANSITION",
            f"task {task.status.value} cannot be acknowledged",
        )
    task.status = TaskStatus.ACKNOWLEDGED
    await _task_event(session, task, actor_id, "TASK_ACKNOWLEDGED")
    return task


async def task_start(
    session: AsyncSession, task: RecoveryTask, *, actor_id: str
) -> RecoveryTask:
    if TaskStatus.IN_PROGRESS not in _TASK_FLOW.get(task.status, set()):
        raise conflict(
            "INVALID_TRANSITION",
            f"task {task.status.value} cannot start",
        )
    task.status = TaskStatus.IN_PROGRESS
    await _task_event(session, task, actor_id, "TASK_IN_PROGRESS")
    return task


async def task_complete(
    session: AsyncSession,
    task: RecoveryTask,
    *,
    actor_id: str,
    note: str | None,
    evidence_event_id: _uuid.UUID | None,
) -> RecoveryTask:
    if not note:
        raise bad_request(
            "NOTE_REQUIRED", "completion_note is required (doc 08 §1)"
        )
    if (
        task.task_type == TaskType.CONFIRM_LOADING
        and evidence_event_id is None
    ):
        raise bad_request(
            "EVIDENCE_REQUIRED",
            "CONFIRM_LOADING requires completion_evidence_event_id",
        )
    if TaskStatus.COMPLETED not in _TASK_FLOW.get(task.status, set()):
        raise conflict(
            "INVALID_TRANSITION",
            f"task {task.status.value} cannot be completed",
        )
    if evidence_event_id is not None:
        event = await session.get(CanonicalEvent, evidence_event_id)
        if event is None:
            raise not_found(
                "EVENT_NOT_FOUND", f"event {evidence_event_id}"
            )
    task.status = TaskStatus.COMPLETED
    task.completed_at = get_clock().now()
    task.completion_note = note
    task.completion_evidence_event_id = evidence_event_id
    await _task_event(session, task, actor_id, "TASK_COMPLETED")
    return task


# --------------------------------------------------------- event-driven side


async def verify_on_event(
    session: AsyncSession, journey: BagJourney, event: CanonicalEvent
) -> RecoveryCase | None:
    """Authoritative canonical event → system verification of any open
    case on the journey (doc 07 §2, 11 §4)."""
    case = await _open_case_for(session, journey.id)
    if case is None or case.status in TERMINAL_CASE_STATUSES:
        return None
    try:
        return await verify(
            session, case, event=event, actor_id="case-verifier"
        )
    except conflict:
        return case


async def mirror_handler_task(
    session: AsyncSession, env
) -> RecoveryTask | None:
    """HANDLING_TASK_* events update linked task rows so a handler working
    in their own system progresses the BagFlow case (doc 08 §7)."""
    external_id = (env.attributes or {}).get("external_task_id")
    if not external_id:
        return None
    task = (
        await session.execute(
            sa.select(RecoveryTask).where(
                RecoveryTask.external_task_id == external_id
            )
        )
    ).scalar_one_or_none()
    if task is None:
        return None
    target = {
        EventType.HANDLING_TASK_CREATED: TaskStatus.ASSIGNED,
        EventType.HANDLING_TASK_ACKNOWLEDGED: TaskStatus.ACKNOWLEDGED,
        EventType.HANDLING_TASK_COMPLETED: TaskStatus.COMPLETED,
    }.get(env.event_type)
    if target is None:
        return None
    if target == TaskStatus.COMPLETED:
        task.status = TaskStatus.COMPLETED
        task.completed_at = get_clock().now()
        task.completion_note = (
            (env.attributes or {}).get("note") or "completed in handler system"
        )
    else:
        task.status = target
    await _task_event(
        session, task, f"source:{env.source.system}",
        f"HANDLER_{env.event_type.value}",
    )
    return task


# ---------------------------------------------------------------- helpers


async def _open_case_for(
    session: AsyncSession, journey_id: _uuid.UUID
) -> RecoveryCase | None:
    return (
        await session.execute(
            sa.select(RecoveryCase).where(
                RecoveryCase.bag_journey_id == journey_id,
                RecoveryCase.status.notin_(list(TERMINAL_CASE_STATUSES)),
            )
        )
    ).scalar_one_or_none()


async def _recoverable(
    session: AsyncSession,
    journey: BagJourney,
    assessment: ConnectionAssessment | None,
) -> bool | None:
    """Doc 06 §7 feasibility: enough time left for a minimum intervention."""
    cutoff = await _outbound_cutoff(session, journey)
    if cutoff is None:
        return None
    cfg = (
        await session.execute(
            sa.select(StationProcessConfig).where(
                StationProcessConfig.station_id == journey.transfer_station_id
            )
        )
    ).scalar_one_or_none()
    min_intervention = float(
        ((cfg.risk_thresholds or {}).get("min_intervention_min", 20.0))
        if cfg else 20.0
    )
    ttc = (cutoff - get_clock().now()).total_seconds() / 60.0
    return ttc > min_intervention


async def _outbound_cutoff(
    session: AsyncSession, journey: BagJourney
):
    if journey.outbound_flight_id is None:
        return None
    outbound = await session.get(Flight, journey.outbound_flight_id)
    return outbound.baggage_cutoff_at if outbound else None


async def _playbook_for(
    session: AsyncSession, station_id: _uuid.UUID
) -> Playbook | None:
    return (
        await session.execute(
            sa.select(Playbook)
            .where(
                Playbook.station_id == station_id,
                Playbook.name == "default",
            )
            .order_by(Playbook.version.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def _team_for(
    session: AsyncSession, station_id: _uuid.UUID, team_type: str | None
) -> Team | None:
    from bagflow.contracts.enums import EntityStatus

    q = sa.select(Team).where(
        Team.station_id == station_id, Team.status == EntityStatus.ACTIVE
    )
    if team_type:
        q = q.where(Team.team_type == TeamType(team_type))
    return (await session.execute(q.order_by(Team.name).limit(1))).scalar_one_or_none()


def _task_due(step: dict, cutoff, now):
    candidates = [now + timedelta(minutes=DEFAULT_TASK_DUE_MIN)]
    if cutoff is not None and step.get("due_min_before_cutoff") is not None:
        candidates.append(
            cutoff - timedelta(minutes=step["due_min_before_cutoff"])
        )
    return min(candidates)


async def _next_case_number(session: AsyncSession) -> str:
    n = (
        await session.execute(
            sa.select(sa.func.count()).select_from(RecoveryCase)
        )
    ).scalar_one()
    now = get_clock().now()
    return f"RC-{now:%Y%m%d}-{n + 1:05d}"


def _require(case: RecoveryCase, to: CaseStatus) -> None:
    if not can_transition(case, to):
        raise conflict(
            "INVALID_TRANSITION",
            f"case cannot move {case.status.value} → {to.value}",
        )


async def _record(
    session: AsyncSession,
    case: RecoveryCase,
    actor_type: ActorType,
    actor_id: str,
    kind: str,
    *,
    before: dict | None = None,
    detail: dict | None = None,
    audit_action: str | None = None,
    outbox_payload: dict | None = None,
) -> None:
    """Every case change lands in three places (doc 07 §1): case_event
    timeline, audit_record, outbox."""
    session.add(CaseEvent(
        recovery_case_id=case.id,
        actor_type=actor_type,
        actor_id=actor_id,
        event_kind=kind,
        detail=detail or {},
    ))
    await audit.audit(
        session,
        actor_type=actor_type,
        actor_id=actor_id,
        action=audit_action or kind,
        entity_type="RecoveryCase",
        entity_id=str(case.id),
        before=before,
        after={"status": case.status.value, "priority": case.priority.value},
        reason=(detail or {}).get("reason"),
    )
    if outbox_payload is not None:
        await outbox.emit(
            session,
            aggregate_type="RecoveryCase",
            aggregate_id=str(case.id),
            event_type=kind,
            payload=outbox_payload,
        )


async def _task_event(
    session: AsyncSession, task: RecoveryTask, actor_id: str, kind: str
) -> None:
    session.add(CaseEvent(
        recovery_case_id=task.recovery_case_id,
        actor_type=ActorType.USER if not actor_id.startswith("source:") else ActorType.SOURCE,
        actor_id=actor_id,
        event_kind=kind,
        detail={"task_id": str(task.id), "task_type": task.task_type.value,
                "status": task.status.value},
    ))


# ------------------------------------------------------------ read helpers


def recommendations(
    case: RecoveryCase,
    journey: BagJourney | None,
    playbook: Playbook | None,
    factors: list[dict] | None,
) -> list[dict[str, Any]]:
    """Doc 07 §5: next steps from playbook + live contributing factors.
    Each recommendation is traceable to the evidence that motivates it."""
    recs: list[dict[str, Any]] = []
    factor_codes = {f.get("code") for f in (factors or [])}
    state = case.status

    if state in (CaseStatus.OPEN, CaseStatus.ACKNOWLEDGED, CaseStatus.INVESTIGATING,
                 CaseStatus.ESCALATED):
        recs.append({
            "code": "verify_last_event",
            "label": "Verify the last recorded bag event at source",
            "required_role": "TRANSFER_AGENT",
            "evidence_refs": sorted(factor_codes),
            "action_endpoint": f"/api/v1/recovery-cases/{case.id}/resolve",
        })
        if "STALE_SOURCE" in factor_codes or "MISSING_TRANSFER_EVENT" in factor_codes:
            recs.append({
                "code": "check_source_system",
                "label": "Check feed health — evidence may be missing",
                "required_role": "CONTROLLER",
                "evidence_refs": ["STALE_SOURCE", "MISSING_TRANSFER_EVENT"],
                "action_endpoint": "/api/v1/integrations/sources",
            })
        if "FEASIBILITY_MARGIN" in factor_codes or case.priority == CasePriority.P2_HIGH:
            recs.append({
                "code": "initiate_alternative_recovery",
                "label": "Start alternative recovery — connection may be unmakeable",
                "required_role": "CONTROLLER",
                "evidence_refs": ["FEASIBILITY_MARGIN"],
                "action_endpoint": f"/api/v1/recovery-cases/{case.id}/resolve",
            })
        recs.append({
            "code": "escalate_to_supervisor",
            "label": "Escalate to supervisor",
            "required_role": "HANDLER_SUPERVISOR",
            "evidence_refs": [],
            "action_endpoint": f"/api/v1/recovery-cases/{case.id}/escalate",
        })
    if state == CaseStatus.AWAITING_VERIFICATION:
        recs.append({
            "code": "verify_loading",
            "label": "Await authoritative loading/recovery event",
            "required_role": "SYSTEM",
            "evidence_refs": ["BAG_LOADING_CONFIRMED", "BAG_RECOVERY_CONFIRMED"],
            "action_endpoint": f"/api/v1/recovery-cases/{case.id}/verify",
        })
    return recs
