"""User authentication + RBAC (doc 10).

`POST /api/v1/auth/login` → JWT access token. Route deps:
`get_current_user` resolves a Principal (roles + scopes + teams);
`require("cases:assign")` enforces the capability matrix; scope is
checked against the target entity at the route/service layer.
"""

import uuid as _uuid
from dataclasses import dataclass, field

import sqlalchemy as sa
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.contracts.enums import Role, TeamType, UserStatus
from bagflow.modules.identity.models import (
    RefreshToken,
    Team,
    User,
    UserRole,
)
from bagflow.modules.identity.models import (
    TeamMembership as TeamMembershipModel,
)
from bagflow.shared.clock import get_clock
from bagflow.shared.config import get_settings
from bagflow.shared.db import get_session
from bagflow.shared.errors import ApiError, forbidden
from bagflow.shared.security import (
    decode_access_token,
    hash_token,
    mint_access_token,
    new_refresh_token,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

_ph = PasswordHasher()

# capability matrix (doc 10 §3) — default; org policy_overrides may amend
CAPABILITIES: dict[str, set[Role]] = {
    "cases:view": {
        Role.CONTROLLER, Role.TRANSFER_AGENT, Role.HANDLER_SUPERVISOR,
        Role.STATION_OPS_MANAGER, Role.ANALYST, Role.ADMIN,
    },
    "cases:create": {Role.CONTROLLER, Role.ADMIN},
    "cases:assign": {Role.CONTROLLER, Role.HANDLER_SUPERVISOR, Role.ADMIN},
    "cases:escalate": {Role.CONTROLLER, Role.HANDLER_SUPERVISOR, Role.ADMIN},
    "cases:resolve": {
        Role.CONTROLLER, Role.TRANSFER_AGENT, Role.HANDLER_SUPERVISOR, Role.ADMIN,
    },
    "cases:verify": {Role.ADMIN},  # system transitions; admin override only
    "cases:comment": {
        Role.CONTROLLER, Role.TRANSFER_AGENT, Role.HANDLER_SUPERVISOR,
        Role.STATION_OPS_MANAGER, Role.ADMIN,
    },
    "tasks:create": {Role.CONTROLLER, Role.HANDLER_SUPERVISOR, Role.ADMIN},
    "tasks:update": {
        Role.CONTROLLER, Role.TRANSFER_AGENT, Role.HANDLER_SUPERVISOR, Role.ADMIN,
    },
    "events:manual": {
        Role.CONTROLLER, Role.HANDLER_SUPERVISOR,
        Role.STATION_OPS_MANAGER, Role.ADMIN,
    },
    "analytics:view": {
        Role.CONTROLLER, Role.HANDLER_SUPERVISOR,
        Role.STATION_OPS_MANAGER, Role.ANALYST, Role.ADMIN,
    },
    "integrations:reprocess": {Role.ADMIN},
    "admin:rebuild": {Role.ADMIN},
    "admin:config": {Role.ADMIN},
    "admin:sources": {Role.ADMIN},
    "admin:users": {Role.ADMIN},
    "admin:teams": {Role.ADMIN},
    "audit:view": {Role.ADMIN},
    "integrations:view": {
        Role.CONTROLLER, Role.HANDLER_SUPERVISOR,
        Role.STATION_OPS_MANAGER, Role.ANALYST, Role.ADMIN,
    },
}


@dataclass
class Principal:
    user: User
    roles: list[UserRole]
    team_ids: list[_uuid.UUID] = field(default_factory=list)
    supervised_team_ids: list[_uuid.UUID] = field(default_factory=list)

    @property
    def id(self) -> _uuid.UUID:
        return self.user.id

    def has(self, capability: str) -> bool:
        allowed = CAPABILITIES.get(capability, set())
        return any(r.role in allowed for r in self.roles)

    def scoped_station_ids(self) -> set[_uuid.UUID | None]:
        return {r.scope_station_id for r in self.roles}

    def bag_tag(self, tag: str | None) -> str | None:
        """Doc 14: bag tags are masked for non-operational roles. Any
        operational role on the principal unmasks; analyst-only (or
        role-less) callers get `…<last4>`."""
        if tag is None:
            return None
        operational = set(Role) - {Role.ANALYST}
        if any(r.role in operational for r in self.roles):
            return tag
        return f"…{tag[-4:]}"

    def in_station(self, station_id: _uuid.UUID | None) -> bool:
        scopes = self.scoped_station_ids()
        return None in scopes or station_id in scopes

    def is_role(self, role: Role) -> bool:
        return any(r.role == role for r in self.roles)


class LoginRequest(BaseModel):
    email: str
    password: str


@router.post("/login")
async def login(
    body: LoginRequest, session: AsyncSession = Depends(get_session)
) -> dict:
    user = (
        await session.execute(sa.select(User).where(User.email == body.email))
    ).scalar_one_or_none()
    if user is None or user.password_hash is None:
        raise ApiError(401, "UNAUTHENTICATED", "invalid credentials")
    try:
        _ph.verify(user.password_hash, body.password)
    except VerifyMismatchError:
        raise ApiError(401, "UNAUTHENTICATED", "invalid credentials") from None
    if user.status != UserStatus.ACTIVE:
        raise ApiError(401, "UNAUTHENTICATED", "account not active")

    roles = (
        await session.execute(
            sa.select(UserRole).where(UserRole.user_id == user.id)
        )
    ).scalars().all()
    access = _mint_access(user, roles)
    refresh = await _mint_refresh(session, user)
    await session.commit()
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": get_settings().jwt_access_ttl_seconds,
        "user": {
            "id": str(user.id),
            "email": user.email,
            "display_name": user.display_name,
            "roles": [r.role.value for r in roles],
        },
    }


def _mint_access(user: User, roles) -> str:
    settings = get_settings()
    return mint_access_token(
        user_id=user.id,
        org_id=user.organisation_id,
        roles=[
            {
                "role": r.role.value,
                "station": str(r.scope_station_id) if r.scope_station_id else None,
                "area": r.scope_area,
            }
            for r in roles
        ],
        secret=settings.jwt_secret,
        alg=settings.jwt_alg,
        ttl_seconds=settings.jwt_access_ttl_seconds,
    )


async def _mint_refresh(
    session: AsyncSession, user: User, *, family_id: _uuid.UUID | None = None
) -> str:
    """Issue a refresh token; only the hash is stored."""
    from datetime import timedelta

    raw = new_refresh_token()
    session.add(
        RefreshToken(
            user_id=user.id,
            family_id=family_id or _uuid.uuid4(),
            token_hash=hash_token(raw),
            expires_at=(
                get_clock().now()
                + timedelta(seconds=get_settings().jwt_refresh_ttl_seconds)
            ),
        )
    )
    return raw


class RefreshRequest(BaseModel):
    refresh_token: str


@router.post("/refresh")
async def refresh(
    body: RefreshRequest, session: AsyncSession = Depends(get_session)
) -> dict:
    """Rotate a refresh token → new access + refresh pair (09 §1).

    Reusing an already-rotated token revokes the whole family — that's
    the theft signal (a leaked old token racing the real user's next
    refresh)."""
    row = (
        await session.execute(
            sa.select(RefreshToken).where(
                RefreshToken.token_hash == hash_token(body.refresh_token)
            )
        )
    ).scalar_one_or_none()
    now = get_clock().now()
    if row is not None and row.revoked_at is not None:
        # reuse of a rotated token — kill the family
        await session.execute(
            sa.update(RefreshToken)
            .where(
                RefreshToken.family_id == row.family_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        await session.commit()
        raise ApiError(401, "UNAUTHENTICATED", "refresh token reuse detected")
    if (
        row is None
        or row.expires_at <= now
    ):
        raise ApiError(401, "UNAUTHENTICATED", "invalid or expired refresh token")

    user = await session.get(User, row.user_id)
    if user is None or user.status != UserStatus.ACTIVE:
        raise ApiError(401, "UNAUTHENTICATED", "account not active")
    roles = (
        await session.execute(
            sa.select(UserRole).where(UserRole.user_id == user.id)
        )
    ).scalars().all()
    row.revoked_at = now
    access = _mint_access(user, roles)
    new_refresh = await _mint_refresh(session, user, family_id=row.family_id)
    await session.commit()
    return {
        "access_token": access,
        "refresh_token": new_refresh,
        "token_type": "bearer",
        "expires_in": get_settings().jwt_access_ttl_seconds,
    }


async def get_current_user(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
) -> Principal:
    if not authorization or not authorization.startswith("Bearer "):
        raise ApiError(401, "UNAUTHENTICATED", "Bearer user token required")
    token = authorization.removeprefix("Bearer ").strip()
    settings = get_settings()
    try:
        claims = decode_access_token(
            token, secret=settings.jwt_secret, alg=settings.jwt_alg
        )
    except Exception:
        raise ApiError(401, "UNAUTHENTICATED", "invalid or expired token") from None

    user = await session.get(User, _uuid.UUID(claims["sub"]))
    if user is None or user.status != UserStatus.ACTIVE:
        raise ApiError(401, "UNAUTHENTICATED", "account not active")
    roles = (
        await session.execute(
            sa.select(UserRole).where(UserRole.user_id == user.id)
        )
    ).scalars().all()
    memberships = (
        await session.execute(
            sa.select(TeamMembershipModel).where(
                TeamMembershipModel.user_id == user.id
            )
        )
    ).scalars().all()
    return Principal(
        user=user,
        roles=list(roles),
        team_ids=[m.team_id for m in memberships],
        supervised_team_ids=[m.team_id for m in memberships if m.is_supervisor],
    )


def require(capability: str):
    """Route dependency enforcing the capability matrix (doc 10 §4.1)."""

    async def _dep(
        principal: Principal = Depends(get_current_user),
    ) -> Principal:
        if not principal.has(capability):
            raise forbidden(f"missing capability '{capability}'")
        return principal

    return _dep


@router.get("/me")
async def me(principal: Principal = Depends(get_current_user)) -> dict:
    """Profile + roles + scopes (09 §2)."""
    return {
        "id": str(principal.id),
        "email": principal.user.email,
        "display_name": principal.user.display_name,
        "organisation_id": str(principal.user.organisation_id),
        "roles": [
            {
                "role": r.role.value,
                "scope_station_id": (
                    str(r.scope_station_id) if r.scope_station_id else None
                ),
                "scope_area": r.scope_area,
            }
            for r in principal.roles
        ],
        "team_ids": [str(t) for t in principal.team_ids],
        "capabilities": sorted(
            cap for cap in CAPABILITIES if principal.has(cap)
        ),
    }


async def teams_for(
    session: AsyncSession, *, team_type: TeamType, station_id: _uuid.UUID
) -> list[Team]:
    """Candidate assignment teams for a playbook step."""
    from bagflow.contracts.enums import EntityStatus

    return (
        await session.execute(
            sa.select(Team).where(
                Team.station_id == station_id,
                Team.team_type == team_type,
                Team.status == EntityStatus.ACTIVE,
            )
        )
    ).scalars().all()
