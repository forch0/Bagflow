"""Admin operations (09 §9): projection rebuild + audit search.

`POST /admin/journeys/rebuild` re-folds every canonical event for the
selected journeys — the projector is already a full order-tolerant
recompute, so a rebuild is deterministic and appends a fresh REPLAY
assessment per live journey (16 §3 "full replay").

`GET /admin/audit` is the forensic search surface over the append-only
audit trail. Scope-limited roles cannot narrow it (audit rows carry no
station), so it is admin-only (doc 09 §9).
"""

import uuid as _uuid
from datetime import datetime

import sqlalchemy as sa
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.contracts.enums import ActorType, AssessmentTrigger
from bagflow.modules.identity.auth import Principal, require
from bagflow.modules.journey.models import BagJourney
from bagflow.modules.system.models import AuditRecord
from bagflow.shared import audit, pagination
from bagflow.shared.clock import get_clock
from bagflow.shared.db import get_session
from bagflow.shared.errors import bad_request

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

AdminRebuild = Depends(require("admin:rebuild"))
AdminConfig = Depends(require("admin:config"))
AdminSources = Depends(require("admin:sources"))
AdminUsers = Depends(require("admin:users"))
AdminTeams = Depends(require("admin:teams"))

# admins search the full trail; scoped roles (cases:view) get an own-scope
# view — actor_id is forced to self below (audit rows carry no station)
AuditView = Depends(require("cases:view"))


class RebuildBody(BaseModel):
    journey_id: _uuid.UUID | None = None
    flight_id: _uuid.UUID | None = None
    station_id: _uuid.UUID | None = None


@router.post("/journeys/rebuild", status_code=202)
async def rebuild_journeys(
    body: RebuildBody,
    session: AsyncSession = Depends(get_session),
    principal: Principal = AdminRebuild,
) -> dict:
    """Recompute projections from canonical events + append a REPLAY
    assessment. Safe to run repeatedly (idempotent re-fold)."""
    from bagflow.modules.journey.projector import project_journey
    from bagflow.modules.risk.service import assess_journey

    q = sa.select(BagJourney)
    if body.journey_id:
        q = q.where(BagJourney.id == body.journey_id)
    elif body.flight_id:
        q = q.where(
            sa.or_(
                BagJourney.inbound_flight_id == body.flight_id,
                BagJourney.outbound_flight_id == body.flight_id,
            )
        )
    elif body.station_id:
        q = q.where(BagJourney.transfer_station_id == body.station_id)
    else:
        raise bad_request(
            "REBUILD_SCOPE_REQUIRED",
            "provide journey_id, flight_id, or station_id",
        )
    journeys = (await session.execute(q)).scalars().all()

    now = get_clock().now()
    assessed = 0
    for journey in journeys:
        await project_journey(session, journey, now)
        if await assess_journey(session, journey, AssessmentTrigger.REPLAY):
            assessed += 1
    await audit.audit(
        session,
        actor_type=ActorType.USER,
        actor_id=str(principal.id),
        action="PROJECTION_REBUILT",
        entity_type="BagJourney",
        entity_id="*",
        after={
            "journeys_rebuilt": len(journeys),
            "assessments_appended": assessed,
            "scope": body.model_dump(mode="json"),
        },
    )
    await session.commit()
    return {
        "journeys_rebuilt": len(journeys),
        "assessments_appended": assessed,
    }


def _ts(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


@router.get("/audit")
async def search_audit(
    session: AsyncSession = Depends(get_session),
    principal: Principal = AuditView,
    entity_type: str | None = None,
    entity_id: str | None = None,
    action: str | None = None,
    actor_id: str | None = None,
    actor_type: str | None = None,
    from_: str | None = None,
    to: str | None = None,
    cursor: str | None = None,
    limit: int | None = None,
) -> dict:
    q = sa.select(AuditRecord)
    if not principal.has("audit:view"):
        actor_id = str(principal.id)
    if entity_type:
        q = q.where(AuditRecord.entity_type == entity_type)
    if entity_id:
        q = q.where(AuditRecord.entity_id == entity_id)
    if action:
        q = q.where(AuditRecord.action == action)
    if actor_id:
        q = q.where(AuditRecord.actor_id == actor_id)
    if actor_type:
        q = q.where(AuditRecord.actor_type == ActorType(actor_type))
    if start := _ts(from_):
        q = q.where(AuditRecord.created_at >= start)
    if end := _ts(to):
        q = q.where(AuditRecord.created_at <= end)
    lim = pagination.clamp_limit(limit)
    q = pagination.apply_cursor(
        q, AuditRecord.created_at, AuditRecord.id, cursor, desc=True
    )
    rows = (await session.execute(q.limit(lim + 1))).scalars().all()
    return pagination.page_envelope(
        rows, lim, _audit_view, sort_key=lambda r: r.created_at
    )


def _audit_view(r: AuditRecord) -> dict:
    return {
        "id": str(r.id),
        "created_at": r.created_at.isoformat(),
        "actor_type": r.actor_type.value,
        "actor_id": r.actor_id,
        "action": r.action,
        "entity_type": r.entity_type,
        "entity_id": r.entity_id,
        "before_state": r.before_state,
        "after_state": r.after_state,
        "reason": r.reason,
        "correlation_id": r.correlation_id,
    }


# ── Config CRUD (09 §9) ───────────────────────────────────────────────


@router.get("/stations/{station_id}/config")
async def get_station_config(
    station_id: _uuid.UUID,
    session: AsyncSession = Depends(get_session),
    principal: Principal = AdminConfig,
) -> dict:
    from bagflow.modules.flights.models import StationProcessConfig
    from bagflow.shared.errors import not_found

    cfg = (
        await session.execute(
            sa.select(StationProcessConfig).where(
                StationProcessConfig.station_id == station_id
            )
        )
    ).scalar_one_or_none()
    if cfg is None:
        raise not_found("CONFIG_NOT_FOUND", f"station {station_id} config")
    return _config_view(cfg)


class StationConfigBody(BaseModel):
    min_connection_time_min: int | None = None
    bag_cutoff_before_dep_min: int | None = None
    transfer_milestone_windows: dict | None = None
    risk_thresholds: dict | None = None
    escalation_policy: dict | None = None


@router.put("/stations/{station_id}/config")
async def put_station_config(
    station_id: _uuid.UUID,
    body: StationConfigBody,
    session: AsyncSession = Depends(get_session),
    principal: Principal = AdminConfig,
) -> dict:
    from bagflow.modules.flights.models import StationProcessConfig
    from bagflow.shared.errors import not_found

    cfg = (
        await session.execute(
            sa.select(StationProcessConfig).where(
                StationProcessConfig.station_id == station_id
            )
        )
    ).scalar_one_or_none()
    if cfg is None:
        raise not_found("CONFIG_NOT_FOUND", f"station {station_id} config")
    before = _config_view(cfg)
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(cfg, field, value)
    cfg.version += 1
    await audit.audit(
        session, actor_type=ActorType.USER, actor_id=str(principal.id),
        action="STATION_CONFIG_UPDATED", entity_type="StationProcessConfig",
        entity_id=str(cfg.id), before=before, after=_config_view(cfg),
    )
    await session.commit()
    return _config_view(cfg)


def _config_view(cfg) -> dict:
    return {
        "station_id": str(cfg.station_id),
        "min_connection_time_min": cfg.min_connection_time_min,
        "bag_cutoff_before_dep_min": cfg.bag_cutoff_before_dep_min,
        "transfer_milestone_windows": cfg.transfer_milestone_windows,
        "risk_thresholds": cfg.risk_thresholds,
        "escalation_policy": cfg.escalation_policy,
        "version": cfg.version,
        "updated_at": cfg.updated_at.isoformat(),
    }


# ── Sources ───────────────────────────────────────────────────────────


@router.get("/sources")
async def list_admin_sources(
    session: AsyncSession = Depends(get_session),
    principal: Principal = AdminSources,
) -> dict:
    from bagflow.modules.integrations.models import SourceSystem

    rows = (await session.execute(sa.select(SourceSystem))).scalars().all()
    return {"items": [_source_view(s) for s in rows]}


class SourceCreateBody(BaseModel):
    name: str
    source_type: str
    organisation_id: _uuid.UUID | None = None


@router.post("/sources", status_code=201)
async def create_source(
    body: SourceCreateBody,
    session: AsyncSession = Depends(get_session),
    principal: Principal = AdminSources,
) -> dict:
    """Registers a source and returns its bearer token ONCE (only the
    hash is stored)."""
    from bagflow.contracts.enums import SourceType
    from bagflow.modules.integrations.models import SourceSystem
    from bagflow.shared.errors import conflict
    from bagflow.shared.security import hash_token, new_source_token

    exists = await session.scalar(
        sa.select(SourceSystem.id).where(SourceSystem.name == body.name)
    )
    if exists is not None:
        raise conflict("SOURCE_EXISTS", f"source {body.name} already registered")
    token = new_source_token()
    source = SourceSystem(
        name=body.name,
        source_type=SourceType(body.source_type),
        organisation_id=body.organisation_id,
        token_hash=hash_token(token),
    )
    session.add(source)
    await session.flush()
    await audit.audit(
        session, actor_type=ActorType.USER, actor_id=str(principal.id),
        action="SOURCE_REGISTERED", entity_type="SourceSystem",
        entity_id=str(source.id), after={"name": source.name},
    )
    await session.commit()
    return {**_source_view(source), "token": token}


def _source_view(s) -> dict:
    return {
        "id": str(s.id),
        "name": s.name,
        "source_type": s.source_type.value,
        "status": s.status.value,
        "organisation_id": str(s.organisation_id) if s.organisation_id else None,
    }


# ── Users ─────────────────────────────────────────────────────────────


@router.get("/users")
async def list_admin_users(
    session: AsyncSession = Depends(get_session),
    principal: Principal = AdminUsers,
) -> dict:
    from bagflow.modules.identity.models import User, UserRole

    rows = (
        await session.execute(
            sa.select(User, UserRole)
            .outerjoin(UserRole, UserRole.user_id == User.id)
        )
    ).all()
    users: dict = {}
    for user, role in rows:
        entry = users.setdefault(str(user.id), {
            "id": str(user.id),
            "email": user.email,
            "display_name": user.display_name,
            "status": user.status.value,
            "roles": [],
        })
        if role:
            entry["roles"].append({
                "role": role.role.value,
                "scope_station_id": (
                    str(role.scope_station_id) if role.scope_station_id else None
                ),
                "scope_area": role.scope_area,
            })
    return {"items": list(users.values())}


class UserRoleBody(BaseModel):
    role: str
    scope_station_id: _uuid.UUID | None = None
    scope_area: str | None = None


class UserCreateBody(BaseModel):
    email: str
    display_name: str
    password: str
    organisation_id: _uuid.UUID
    roles: list[UserRoleBody] = []


@router.post("/users", status_code=201)
async def create_user(
    body: UserCreateBody,
    session: AsyncSession = Depends(get_session),
    principal: Principal = AdminUsers,
) -> dict:
    from argon2 import PasswordHasher

    from bagflow.contracts.enums import Role
    from bagflow.modules.identity.models import User, UserRole
    from bagflow.shared.errors import conflict

    exists = await session.scalar(
        sa.select(User.id).where(User.email == body.email)
    )
    if exists is not None:
        raise conflict("USER_EXISTS", f"user {body.email} already exists")
    user = User(
        organisation_id=body.organisation_id,
        email=body.email,
        display_name=body.display_name,
        password_hash=PasswordHasher().hash(body.password),
    )
    session.add(user)
    await session.flush()
    for r in body.roles:
        session.add(UserRole(
            user_id=user.id, role=Role(r.role),
            scope_station_id=r.scope_station_id, scope_area=r.scope_area,
        ))
    await audit.audit(
        session, actor_type=ActorType.USER, actor_id=str(principal.id),
        action="USER_CREATED", entity_type="User", entity_id=str(user.id),
        after={"email": user.email, "roles": [r.role for r in body.roles]},
    )
    await session.commit()
    return {
        "id": str(user.id), "email": user.email,
        "display_name": user.display_name, "status": user.status.value,
    }


# ── Teams ─────────────────────────────────────────────────────────────


@router.get("/teams")
async def list_admin_teams(
    session: AsyncSession = Depends(get_session),
    principal: Principal = AdminTeams,
) -> dict:
    from bagflow.modules.identity.models import Team, TeamMembership

    teams = (await session.execute(sa.select(Team))).scalars().all()
    member_counts = dict(
        (
            await session.execute(
                sa.select(TeamMembership.team_id, sa.func.count())
                .group_by(TeamMembership.team_id)
            )
        ).all()
    )
    return {
        "items": [
            {
                "id": str(t.id),
                "name": t.name,
                "team_type": t.team_type.value,
                "station_id": str(t.station_id),
                "status": t.status.value,
                "members": member_counts.get(t.id, 0),
            }
            for t in teams
        ]
    }


class TeamCreateBody(BaseModel):
    name: str
    team_type: str
    station_id: _uuid.UUID
    organisation_id: _uuid.UUID
    supervisor_ids: list[_uuid.UUID] = []
    member_ids: list[_uuid.UUID] = []


@router.post("/teams", status_code=201)
async def create_team(
    body: TeamCreateBody,
    session: AsyncSession = Depends(get_session),
    principal: Principal = AdminTeams,
) -> dict:
    from bagflow.contracts.enums import TeamType
    from bagflow.modules.identity.models import Team, TeamMembership

    team = Team(
        organisation_id=body.organisation_id,
        station_id=body.station_id,
        name=body.name,
        team_type=TeamType(body.team_type),
    )
    session.add(team)
    await session.flush()
    for uid in {*body.member_ids, *body.supervisor_ids}:
        session.add(TeamMembership(
            team_id=team.id, user_id=uid,
            is_supervisor=uid in body.supervisor_ids,
        ))
    await audit.audit(
        session, actor_type=ActorType.USER, actor_id=str(principal.id),
        action="TEAM_CREATED", entity_type="Team", entity_id=str(team.id),
        after={"name": team.name},
    )
    await session.commit()
    return {
        "id": str(team.id), "name": team.name,
        "team_type": team.team_type.value, "station_id": str(team.station_id),
    }
