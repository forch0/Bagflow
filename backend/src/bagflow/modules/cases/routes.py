"""Recovery-case + task endpoints (docs 07-09). RBAC per doc 10;
mutating commands accept Idempotency-Key (doc 07 §9)."""

import uuid as _uuid
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.contracts.enums import (
    ActorType,
    CaseStatus,
    EntityStatus,
    ResolutionCode,
    Role,
    StationStatus,
    TaskStatus,
    TaskType,
)
from bagflow.modules.cases import engine
from bagflow.modules.cases.models import (
    CaseComment,
    CaseEvent,
    RecoveryCase,
    RecoveryTask,
)
from bagflow.modules.flights.models import Playbook
from bagflow.modules.identity.auth import Principal, require
from bagflow.modules.identity.models import Station, Team, User
from bagflow.modules.journey.models import Bag, BagJourney
from bagflow.modules.risk.models import ConnectionAssessment
from bagflow.shared import idempotency, pagination
from bagflow.shared.db import get_session
from bagflow.shared.errors import not_found
from bagflow.shared.ratelimit import user_rate_limit

router = APIRouter(prefix="/api/v1", tags=["cases"])

# capability-enforcing dependencies (doc 10 §4.1) — module-level so
# ruff B008 doesn't flag require() calls inside Depends defaults
CasesView = Depends(require("cases:view"))
CasesCreate = Depends(require("cases:create"))
CasesAssign = Depends(require("cases:assign"))
CasesEscalate = Depends(require("cases:escalate"))
CasesResolve = Depends(require("cases:resolve"))
CasesVerify = Depends(require("cases:verify"))
CasesComment = Depends(require("cases:comment"))
TasksCreate = Depends(require("tasks:create"))
TasksUpdate = Depends(require("tasks:update"))

# stricter bucket on case creation (09 §11): 30/min per user
StrictLimit = Depends(user_rate_limit())


# ------------------------------------------------------------------ queue


@router.get("/recovery-cases")
async def queue(
    session: AsyncSession = Depends(get_session),
    principal: Principal = CasesView,
    station: _uuid.UUID | None = None,
    flight_id: _uuid.UUID | None = None,
    risk_level: str | None = None,
    status: str | None = None,
    team: _uuid.UUID | None = None,
    assigned_to_me: bool = False,
    overdue: bool = False,
    sort: str = "priority",
    limit: int = 100,
    cursor: str | None = None,
) -> dict:
    """Case queue (09 §6): scoped by role + station per doc 10. Sorting is
    computed (priority → deadline → age), so the opaque cursor encodes
    the offset into the sorted window."""
    q = sa.select(RecoveryCase, BagJourney, Bag).join(
        BagJourney, RecoveryCase.bag_journey_id == BagJourney.id
    ).join(Bag, BagJourney.bag_id == Bag.id)
    # scope filter: cross-tenant reads impossible by construction (10 §4.2)
    if principal.is_role(Role.TRANSFER_AGENT) and not principal.is_role(Role.ADMIN):
        q = q.where(
            sa.or_(
                RecoveryCase.assigned_user_id == principal.id,
                RecoveryCase.assigned_team_id.in_(principal.team_ids or [_uuid.UUID(int=0)]),
            )
        )
    if station:
        q = q.where(BagJourney.transfer_station_id == station)
    else:
        scoped = principal.scoped_station_ids()
        if None not in scoped:
            q = q.where(BagJourney.transfer_station_id.in_(list(scoped)))
    if flight_id:
        q = q.where(BagJourney.outbound_flight_id == flight_id)
    if status:
        q = q.where(RecoveryCase.status == CaseStatus(status))
    if team:
        q = q.where(RecoveryCase.assigned_team_id == team)
    if assigned_to_me:
        q = q.where(RecoveryCase.assigned_user_id == principal.id)
    if overdue:
        from bagflow.shared.clock import get_clock

        q = q.where(
            RecoveryCase.review_deadline_at.is_not(None),
            RecoveryCase.review_deadline_at < get_clock().now(),
        )

    rows = (await session.execute(q)).all()
    latest = await _latest_assessments(
        session, [c.id for c, _, _ in rows], by="journey"
    )
    items = []
    for case, journey, bag in rows:
        assess = latest.get(journey.id)
        if risk_level and (assess is None or assess.risk_category.value != risk_level):
            continue
        items.append(_queue_item(case, journey, bag, assess, principal))
    items.sort(key=_sort_key(sort))
    start = pagination.cursor_offset(cursor)
    lim = min(limit, 500)
    window = items[start:start + lim]
    out: dict[str, Any] = {"items": window}
    if start + lim < len(items):
        out["next_cursor"] = pagination.encode_offset(start + lim)
    return out


def _sort_key(sort: str):
    prio = {"P1_CRITICAL": 0, "P2_HIGH": 1, "P3_MEDIUM": 2, "P4_LOW": 3}
    if sort == "deadline":
        return lambda i: (i["review_deadline_at"] or "9999", i["opened_at"])
    if sort == "age":
        return lambda i: i["opened_at"]
    return lambda i: (prio.get(i["priority"], 9),
                      i["review_deadline_at"] or "9999", i["opened_at"])


def _queue_item(
    case: RecoveryCase,
    journey: BagJourney,
    bag: Bag,
    assess,
    principal: Principal,
) -> dict:
    return {
        "id": str(case.id),
        "case_number": case.case_number,
        "bag_journey_id": str(case.bag_journey_id),
        "bag_id": str(bag.id),
        "bag_tag_reference": principal.bag_tag(bag.bag_tag_reference),
        "priority": case.priority.value,
        "status": case.status.value,
        "assigned_team_id": str(case.assigned_team_id) if case.assigned_team_id else None,
        "assigned_user_id": str(case.assigned_user_id) if case.assigned_user_id else None,
        "review_deadline_at": case.review_deadline_at,
        "opened_at": case.opened_at,
        "transfer_station_id": str(journey.transfer_station_id),
        "outbound_flight_id": (
            str(journey.outbound_flight_id)
            if journey.outbound_flight_id else None
        ),
        "journey_status": journey.journey_status.value,
        "risk_category": assess.risk_category.value if assess else None,
        "risk_score": assess.risk_score if assess else None,
        "data_confidence": assess.data_confidence if assess else None,
    }


async def _latest_assessments(
    session: AsyncSession, ids: list[_uuid.UUID], *, by: str
) -> dict:
    """Latest assessment per journey for a batch of case ids."""
    if not ids:
        return {}
    sub = (
        sa.select(
            ConnectionAssessment.bag_journey_id,
            sa.func.max(ConnectionAssessment.assessed_at).label("mx"),
        )
        .group_by(ConnectionAssessment.bag_journey_id)
        .subquery()
    )
    rows = (
        await session.execute(
            sa.select(ConnectionAssessment, BagJourney.id)
            .join(BagJourney, ConnectionAssessment.bag_journey_id == BagJourney.id)
            .join(
                sub,
                sa.and_(
                    ConnectionAssessment.bag_journey_id == sub.c.bag_journey_id,
                    ConnectionAssessment.assessed_at == sub.c.mx,
                ),
            )
            .join(RecoveryCase, RecoveryCase.bag_journey_id == BagJourney.id)
            .where(RecoveryCase.id.in_(ids))
        )
    ).all()
    out: dict[Any, Any] = {}
    for assess, journey_id in rows:
        key = journey_id if by == "journey" else None
        if key is not None and (
            key not in out or assess.id > out[key].id
        ):
            out[key] = assess
    return out


# --------------------------------------------------------------- case CRUD


class OpenCaseBody(BaseModel):
    bag_journey_id: _uuid.UUID
    reason: str


@router.post("/recovery-cases", status_code=201)
async def open_case(
    body: OpenCaseBody,
    session: AsyncSession = Depends(get_session),
    _limit: None = StrictLimit,
    principal: Principal = CasesCreate,
    idempotency_key: str | None = Header(default=None),
) -> dict:
    """Manual open (Controller+ per doc 09 §6)."""
    journey = await session.get(BagJourney, body.bag_journey_id)
    if journey is None:
        raise not_found("JOURNEY_NOT_FOUND", f"journey {body.bag_journey_id}")
    _scope_guard(principal, journey)
    # idempotency check precedes domain short-circuits: a reused key with
    # a different payload must 409 even when the case already exists
    replay = await _idem(session, idempotency_key, principal, body)
    if replay is not None:
        return replay
    existing = await engine._open_case_for(session, journey.id)
    if existing is not None:
        return _case_view(existing, replayed=True)

    assessment = (
        await session.execute(
            sa.select(ConnectionAssessment)
            .where(ConnectionAssessment.bag_journey_id == journey.id)
            .order_by(
                ConnectionAssessment.assessed_at.desc(),
                ConnectionAssessment.id.desc(),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    case = await engine.open_case(
        session, journey, assessment,
        actor_type=ActorType.USER, actor_id=str(principal.id),
        reason=body.reason,
    )
    await session.commit()
    view = _case_view(case)
    await _idem_store(session, idempotency_key, principal, body, view)
    await session.commit()
    return view


@router.get("/recovery-cases/{case_id}")
async def get_case(
    case_id: _uuid.UUID,
    session: AsyncSession = Depends(get_session),
    principal: Principal = CasesView,
) -> dict:
    case, journey = await _load_case(session, case_id)
    _scope_guard(principal, journey)
    latest = await _latest_assessments(session, [case.id], by="journey")
    tasks = (
        await session.execute(
            sa.select(RecoveryTask).where(RecoveryTask.recovery_case_id == case.id)
        )
    ).scalars().all()
    comments = (
        await session.execute(
            sa.select(CaseComment).where(CaseComment.recovery_case_id == case.id)
            .order_by(CaseComment.created_at)
        )
    ).scalars().all()
    playbook = (
        await session.execute(
            sa.select(Playbook)
            .where(Playbook.station_id == journey.transfer_station_id,
                   Playbook.name == "default")
            .order_by(Playbook.version.desc()).limit(1)
        )
    ).scalar_one_or_none()
    assess = latest.get(journey.id)
    bag = await session.get(Bag, journey.bag_id)
    view = _case_view(case)
    view["journey"] = {
        "id": str(journey.id),
        "status": journey.journey_status.value,
        "data_quality": journey.data_quality.value,
        "quality_flags": journey.quality_flags,
        "bag_id": str(journey.bag_id),
        "bag_tag_reference": (
            principal.bag_tag(bag.bag_tag_reference) if bag else None
        ),
    }
    view["latest_assessment"] = (
        {
            "risk_score": assess.risk_score,
            "risk_category": assess.risk_category.value,
            "data_confidence": assess.data_confidence,
            "contributing_factors": assess.contributing_factors,
            "assessed_at": assess.assessed_at,
        }
        if assess else None
    )
    view["recommended_next_steps"] = engine.recommendations(
        case, journey, playbook,
        assess.contributing_factors if assess else [],
    )
    view["tasks"] = [_task_view(t) for t in tasks]
    view["comments"] = [
        {
            "id": str(c.id), "author_user_id": str(c.author_user_id),
            "body": c.body, "created_at": c.created_at,
        }
        for c in comments
    ]
    view["verification_event_id"] = (
        str(case.verification_event_id) if case.verification_event_id else None
    )
    view["resolution_code"] = (
        case.resolution_code.value if case.resolution_code else None
    )
    return view


@router.get("/recovery-cases/{case_id}/events")
async def case_events(
    case_id: _uuid.UUID,
    session: AsyncSession = Depends(get_session),
    principal: Principal = CasesView,
) -> dict:
    case, journey = await _load_case(session, case_id)
    _scope_guard(principal, journey)
    rows = (
        await session.execute(
            sa.select(CaseEvent)
            .where(CaseEvent.recovery_case_id == case.id)
            .order_by(CaseEvent.created_at)
        )
    ).scalars().all()
    return {
        "items": [
            {
                "id": str(e.id),
                "event_kind": e.event_kind,
                "actor_type": e.actor_type.value,
                "actor_id": e.actor_id,
                "detail": e.detail,
                "created_at": e.created_at,
            }
            for e in rows
        ]
    }


# -------------------------------------------------------------- transitions


class AssignBody(BaseModel):
    team_id: _uuid.UUID | None = None
    user_id: _uuid.UUID | None = None
    reason: str


class ReasonBody(BaseModel):
    reason: str


class ResolveBody(BaseModel):
    resolution_code: ResolutionCode
    note: str | None = None


class VerifyBody(BaseModel):
    event_id: _uuid.UUID


class CommentBody(BaseModel):
    body: str


@router.post("/recovery-cases/{case_id}/acknowledge")
async def acknowledge_case(
    case_id: _uuid.UUID,
    session: AsyncSession = Depends(get_session),
    principal: Principal = CasesView,
    idempotency_key: str | None = Header(default=None),
) -> dict:
    case, journey = await _load_case(session, case_id)
    _scope_guard(principal, journey)
    replay = await _idem(session, idempotency_key, principal, {"case_id": str(case_id)})
    if replay is not None:
        return replay
    await engine.acknowledge(session, case, actor_id=str(principal.id))
    await session.commit()
    view = _case_view(case)
    await _idem_store(session, idempotency_key, principal, {"case_id": str(case_id)}, view)
    await session.commit()
    return view


@router.post("/recovery-cases/{case_id}/assign")
async def assign_case(
    case_id: _uuid.UUID,
    body: AssignBody,
    session: AsyncSession = Depends(get_session),
    principal: Principal = CasesAssign,
    idempotency_key: str | None = Header(default=None),
) -> dict:
    case, journey = await _load_case(session, case_id)
    _scope_guard(principal, journey)
    if body.user_id is not None:
        target = await session.get(User, body.user_id)
        if target is None:
            raise not_found("USER_NOT_FOUND", f"user {body.user_id}")
    payload = {"case_id": str(case_id), **body.model_dump(mode="json")}
    replay = await _idem(session, idempotency_key, principal, payload)
    if replay is not None:
        return replay
    await engine.assign(
        session, case, actor_id=str(principal.id),
        team_id=body.team_id, user_id=body.user_id, reason=body.reason,
    )
    await session.commit()
    view = _case_view(case)
    await _idem_store(session, idempotency_key, principal, payload, view)
    await session.commit()
    return view


@router.post("/recovery-cases/{case_id}/escalate")
async def escalate_case(
    case_id: _uuid.UUID,
    body: ReasonBody,
    session: AsyncSession = Depends(get_session),
    principal: Principal = CasesEscalate,
    idempotency_key: str | None = Header(default=None),
) -> dict:
    case, journey = await _load_case(session, case_id)
    _scope_guard(principal, journey)
    payload = {"case_id": str(case_id), **body.model_dump(mode="json")}
    replay = await _idem(session, idempotency_key, principal, payload)
    if replay is not None:
        return replay
    await engine.escalate(
        session, case, actor_type=ActorType.USER,
        actor_id=str(principal.id), reason=body.reason,
    )
    await session.commit()
    view = _case_view(case)
    await _idem_store(session, idempotency_key, principal, payload, view)
    await session.commit()
    return view


@router.post("/recovery-cases/{case_id}/resolve")
async def resolve_case(
    case_id: _uuid.UUID,
    body: ResolveBody,
    session: AsyncSession = Depends(get_session),
    principal: Principal = CasesResolve,
    idempotency_key: str | None = Header(default=None),
) -> dict:
    case, journey = await _load_case(session, case_id)
    _scope_guard(principal, journey)
    payload = {"case_id": str(case_id), **body.model_dump(mode="json")}
    replay = await _idem(session, idempotency_key, principal, payload)
    if replay is not None:
        return replay
    await engine.resolve(
        session, case, actor_id=str(principal.id),
        resolution_code=body.resolution_code, note=body.note,
    )
    await session.commit()
    view = _case_view(case)
    await _idem_store(session, idempotency_key, principal, payload, view)
    await session.commit()
    return view


@router.post("/recovery-cases/{case_id}/verify")
async def verify_case(
    case_id: _uuid.UUID,
    body: VerifyBody,
    session: AsyncSession = Depends(get_session),
    principal: Principal = CasesVerify,
    idempotency_key: str | None = Header(default=None),
) -> dict:
    """System/admin override: event must be authoritative (doc 07 §2)."""
    case, journey = await _load_case(session, case_id)
    _scope_guard(principal, journey)
    payload = {"case_id": str(case_id), **body.model_dump(mode="json")}
    replay = await _idem(session, idempotency_key, principal, payload)
    if replay is not None:
        return replay
    from bagflow.modules.journey.models import CanonicalEvent

    event = await session.get(CanonicalEvent, body.event_id)
    if event is None:
        raise not_found("EVENT_NOT_FOUND", f"event {body.event_id}")
    await engine.verify(session, case, event=event, actor_id=str(principal.id))
    await session.commit()
    view = _case_view(case)
    await _idem_store(session, idempotency_key, principal, payload, view)
    await session.commit()
    return view


@router.post("/recovery-cases/{case_id}/comments", status_code=201)
async def add_comment(
    case_id: _uuid.UUID,
    body: CommentBody,
    session: AsyncSession = Depends(get_session),
    principal: Principal = CasesComment,
) -> dict:
    case, journey = await _load_case(session, case_id)
    _scope_guard(principal, journey)
    row = await engine.comment(
        session, case, author_user_id=principal.id, body=body.body
    )
    await session.commit()
    return {
        "id": str(row.id), "author_user_id": str(row.author_user_id),
        "body": row.body, "created_at": row.created_at,
    }


# -------------------------------------------------------------------- tasks


class CreateTaskBody(BaseModel):
    recovery_case_id: _uuid.UUID
    task_type: TaskType
    team_id: _uuid.UUID | None = None
    ack_within_min: int = 5
    due_min: int = 30


class CompleteTaskBody(BaseModel):
    note: str
    evidence_event_id: _uuid.UUID | None = None


@router.get("/tasks")
async def list_tasks(
    session: AsyncSession = Depends(get_session),
    principal: Principal = TasksUpdate,
    mine: bool = False,
    team: _uuid.UUID | None = None,
    case: _uuid.UUID | None = None,
    status: str | None = None,
    overdue: bool = False,
    limit: int = 100,
) -> dict:
    q = sa.select(RecoveryTask)
    if mine:
        q = q.where(
            sa.or_(
                RecoveryTask.assigned_user_id == principal.id,
                RecoveryTask.assigned_team_id.in_(
                    principal.team_ids or [_uuid.UUID(int=0)]
                ),
            )
        )
    elif principal.is_role(Role.TRANSFER_AGENT) and not principal.is_role(Role.ADMIN):
        q = q.where(
            RecoveryTask.assigned_team_id.in_(
                principal.team_ids or [_uuid.UUID(int=0)]
            )
        )
    if team:
        q = q.where(RecoveryTask.assigned_team_id == team)
    if case:
        q = q.where(RecoveryTask.recovery_case_id == case)
    if status:
        q = q.where(RecoveryTask.status == TaskStatus(status))
    if overdue:
        from bagflow.shared.clock import get_clock

        q = q.where(
            RecoveryTask.due_at.is_not(None),
            RecoveryTask.due_at < get_clock().now(),
            RecoveryTask.status.in_(
                [TaskStatus.PENDING, TaskStatus.ASSIGNED,
                 TaskStatus.ACKNOWLEDGED, TaskStatus.IN_PROGRESS]
            ),
        )
    rows = (
        await session.execute(
            q.order_by(RecoveryTask.due_at.asc().nulls_last())
            .limit(min(limit, 500))
        )
    ).scalars().all()
    return {"items": [_task_view(t) for t in rows]}


@router.post("/tasks", status_code=201)
async def create_task(
    body: CreateTaskBody,
    session: AsyncSession = Depends(get_session),
    principal: Principal = TasksCreate,
) -> dict:
    case = await session.get(RecoveryCase, body.recovery_case_id)
    if case is None:
        raise not_found("CASE_NOT_FOUND", f"case {body.recovery_case_id}")
    journey = await session.get(BagJourney, case.bag_journey_id)
    _scope_guard(principal, journey)
    task = await engine.create_task(
        session, case, task_type=body.task_type, team_id=body.team_id,
        actor_id=str(principal.id),
        ack_within_min=body.ack_within_min, due_min=body.due_min,
    )
    await session.commit()
    return _task_view(task)


@router.post("/tasks/{task_id}/accept")
async def accept_task(
    task_id: _uuid.UUID,
    session: AsyncSession = Depends(get_session),
    principal: Principal = TasksUpdate,
    idempotency_key: str | None = Header(default=None),
) -> dict:
    task = await _load_task(session, task_id)
    _task_scope_guard(principal, task)
    payload = {"task_id": str(task_id), "op": "accept"}
    replay = await _idem(session, idempotency_key, principal, payload)
    if replay is not None:
        return replay
    await engine.task_accept(session, task, actor_id=str(principal.id))
    task.assigned_user_id = task.assigned_user_id or principal.id
    await session.commit()
    view = _task_view(task)
    await _idem_store(session, idempotency_key, principal, payload, view)
    await session.commit()
    return view


@router.post("/tasks/{task_id}/start")
async def start_task(
    task_id: _uuid.UUID,
    session: AsyncSession = Depends(get_session),
    principal: Principal = TasksUpdate,
) -> dict:
    task = await _load_task(session, task_id)
    _task_scope_guard(principal, task)
    await engine.task_start(session, task, actor_id=str(principal.id))
    await session.commit()
    return _task_view(task)


@router.post("/tasks/{task_id}/complete")
async def complete_task(
    task_id: _uuid.UUID,
    body: CompleteTaskBody,
    session: AsyncSession = Depends(get_session),
    principal: Principal = TasksUpdate,
    idempotency_key: str | None = Header(default=None),
) -> dict:
    task = await _load_task(session, task_id)
    _task_scope_guard(principal, task)
    payload = {"task_id": str(task_id), "op": "complete",
               **body.model_dump(mode="json")}
    replay = await _idem(session, idempotency_key, principal, payload)
    if replay is not None:
        return replay
    await engine.task_complete(
        session, task, actor_id=str(principal.id),
        note=body.note, evidence_event_id=body.evidence_event_id,
    )
    await session.commit()
    view = _task_view(task)
    await _idem_store(session, idempotency_key, principal, payload, view)
    await session.commit()
    return view


# ------------------------------------------------------------------ helpers


async def _load_case(
    session: AsyncSession, case_id: _uuid.UUID
) -> tuple[RecoveryCase, BagJourney]:
    case = await session.get(RecoveryCase, case_id)
    if case is None:
        raise not_found("CASE_NOT_FOUND", f"case {case_id}")
    journey = await session.get(BagJourney, case.bag_journey_id)
    if journey is None:
        raise not_found("JOURNEY_NOT_FOUND", f"journey {case.bag_journey_id}")
    return case, journey


async def _load_task(session: AsyncSession, task_id: _uuid.UUID) -> RecoveryTask:
    task = await session.get(RecoveryTask, task_id)
    if task is None:
        raise not_found("TASK_NOT_FOUND", f"task {task_id}")
    return task


def _scope_guard(principal: Principal, journey: BagJourney | None) -> None:
    """Station scope enforcement (doc 10 §4.2)."""
    if journey is None:
        return
    if principal.is_role(Role.ADMIN):
        return
    if not principal.in_station(journey.transfer_station_id):
        raise not_found(  # 404 not 403: don't leak the resource's existence
            "CASE_NOT_FOUND", "case not found",
        )


def _task_scope_guard(principal: Principal, task: RecoveryTask) -> None:
    """Agents may only act on tasks owned by them or their teams (08 §3)."""
    if (
        principal.is_role(Role.ADMIN)
        or principal.is_role(Role.CONTROLLER)
        or principal.is_role(Role.HANDLER_SUPERVISOR)
    ):
        return
    if (
        task.assigned_user_id == principal.id
        or task.assigned_team_id in principal.team_ids
    ):
        return
    from bagflow.shared.errors import forbidden

    raise forbidden("task is outside your team scope")


async def _idem(
    session: AsyncSession,
    key: str | None,
    principal: Principal,
    payload: object,
) -> dict | None:
    if not key:
        return None
    res = await idempotency.begin(
        session, key=key, actor_id=str(principal.id), payload=payload
    )
    if res.replayed:
        return {**(res.response or {}), "idempotent_replay": True}
    return None


async def _idem_store(
    session: AsyncSession,
    key: str | None,
    principal: Principal,
    payload: object,
    response: dict,
) -> None:
    if not key:
        return
    await idempotency.store(
        session, key=key, actor_id=str(principal.id),
        payload=payload, response=response,
    )


def _case_view(case: RecoveryCase, *, replayed: bool = False) -> dict:
    view = {
        "id": str(case.id),
        "case_number": case.case_number,
        "bag_journey_id": str(case.bag_journey_id),
        "connection_assessment_id": (
            str(case.connection_assessment_id)
            if case.connection_assessment_id else None
        ),
        "priority": case.priority.value,
        "status": case.status.value,
        "assigned_team_id": (
            str(case.assigned_team_id) if case.assigned_team_id else None
        ),
        "assigned_user_id": (
            str(case.assigned_user_id) if case.assigned_user_id else None
        ),
        "review_deadline_at": _iso(case.review_deadline_at),
        "opened_at": _iso(case.opened_at),
        "acknowledged_at": _iso(case.acknowledged_at),
        "resolved_at": _iso(case.resolved_at),
    }
    if replayed:
        view["idempotent_replay"] = True
    return view


def _task_view(task: RecoveryTask) -> dict:
    return {
        "id": str(task.id),
        "recovery_case_id": str(task.recovery_case_id),
        "task_type": task.task_type.value,
        "status": task.status.value,
        "assigned_team_id": (
            str(task.assigned_team_id) if task.assigned_team_id else None
        ),
        "assigned_user_id": (
            str(task.assigned_user_id) if task.assigned_user_id else None
        ),
        "acknowledge_by_at": _iso(task.acknowledge_by_at),
        "due_at": _iso(task.due_at),
        "completed_at": _iso(task.completed_at),
        "completion_note": task.completion_note,
        "created_at": _iso(task.created_at),
    }


def _iso(value):
    return value.isoformat().replace("+00:00", "Z") if value is not None else None


@router.get("/stations")
async def list_stations(
    session: AsyncSession = Depends(get_session),
    principal: Principal = CasesView,
) -> dict:
    """Station directory for labels/filters — scoped to caller (doc 10)."""
    scoped = principal.scoped_station_ids()
    q = sa.select(Station).where(Station.status == StationStatus.ACTIVE)
    if None not in scoped:
        q = q.where(Station.id.in_(list(scoped)))
    stations = (await session.execute(q)).scalars().all()
    return {
        "items": [
            {
                "id": str(s.id),
                "airport_code": s.airport_code,
                "name": s.name,
                "timezone": s.timezone,
            }
            for s in stations
        ]
    }


@router.get("/teams")
async def list_teams(
    session: AsyncSession = Depends(get_session),
    principal: Principal = CasesView,
) -> dict:
    """Team picker for assignment/task UX — id + name only, no member
    detail (doc 10: roster is operational, not sensitive)."""
    teams = (
        await session.execute(
            sa.select(Team).where(Team.status == EntityStatus.ACTIVE)
        )
    ).scalars().all()
    scoped = principal.scoped_station_ids()
    return {
        "items": [
            {"id": str(t.id), "name": t.name, "station_id": str(t.station_id)}
            for t in teams
            if None in scoped or t.station_id in scoped
        ]
    }
