import uuid as _uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from bagflow.contracts.enums import (
    EntityStatus,
    OrganisationType,
    OrgStatus,
    Role,
    StationStatus,
    TeamType,
    UserStatus,
)
from bagflow.shared.db import Base
from bagflow.shared.orm import created_at_col, ts, updated_at_col, uuid_pk


class Organisation(Base):
    __tablename__ = "organisations"

    id: Mapped[_uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    organisation_type: Mapped[OrganisationType] = mapped_column(
        sa.Enum(OrganisationType), nullable=False
    )
    status: Mapped[OrgStatus] = mapped_column(sa.Enum(OrgStatus), default=OrgStatus.ACTIVE)
    policy_overrides: Mapped[dict | None] = mapped_column(sa.JSON, nullable=True)
    created_at = created_at_col()
    updated_at = updated_at_col()


class Station(Base):
    __tablename__ = "stations"

    id: Mapped[_uuid.UUID] = uuid_pk()
    airport_code: Mapped[str] = mapped_column(sa.String(3), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    timezone: Mapped[str] = mapped_column(sa.String(64), default="UTC")
    status: Mapped[StationStatus] = mapped_column(
        sa.Enum(StationStatus), default=StationStatus.ACTIVE
    )
    created_at = created_at_col()
    updated_at = updated_at_col()


class User(Base):
    __tablename__ = "users"

    id: Mapped[_uuid.UUID] = uuid_pk()
    organisation_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("organisations.id"), nullable=False, index=True
    )
    email: Mapped[str] = mapped_column(sa.String(320), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(sa.String(256), nullable=True)
    status: Mapped[UserStatus] = mapped_column(sa.Enum(UserStatus), default=UserStatus.ACTIVE)
    created_at = created_at_col()
    updated_at = updated_at_col()


class RefreshToken(Base):
    """Rotating refresh token (09 §1): 12h, single-use, family-revocation
    on reuse. Only the SHA-256 hash is stored."""

    __tablename__ = "refresh_tokens"

    id: Mapped[_uuid.UUID] = uuid_pk()
    user_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id"), nullable=False, index=True
    )
    family_id: Mapped[_uuid.UUID] = mapped_column(nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(sa.String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = ts(nullable=False)
    revoked_at: Mapped[datetime | None] = ts(nullable=True)
    created_at = created_at_col()


class UserRole(Base):
    __tablename__ = "user_roles"
    __table_args__ = (
        sa.UniqueConstraint("user_id", "role", "scope_station_id", "scope_area",
                            name="uq_user_role_scope"),
    )

    id: Mapped[_uuid.UUID] = uuid_pk()
    user_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id"), nullable=False, index=True
    )
    role: Mapped[Role] = mapped_column(sa.Enum(Role), nullable=False)
    scope_station_id: Mapped[_uuid.UUID | None] = mapped_column(
        sa.ForeignKey("stations.id"), nullable=True
    )
    scope_area: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    created_at = created_at_col()


class Team(Base):
    __tablename__ = "teams"

    id: Mapped[_uuid.UUID] = uuid_pk()
    organisation_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("organisations.id"), nullable=False, index=True
    )
    station_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("stations.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    team_type: Mapped[TeamType] = mapped_column(sa.Enum(TeamType), nullable=False)
    status: Mapped[EntityStatus] = mapped_column(
        sa.Enum(EntityStatus), default=EntityStatus.ACTIVE
    )
    created_at = created_at_col()
    updated_at = updated_at_col()


class TeamMembership(Base):
    __tablename__ = "team_memberships"
    __table_args__ = (sa.UniqueConstraint("team_id", "user_id", name="uq_team_member"),)

    id: Mapped[_uuid.UUID] = uuid_pk()
    team_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("teams.id"), nullable=False, index=True
    )
    user_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("users.id"), nullable=False, index=True
    )
    is_supervisor: Mapped[bool] = mapped_column(sa.Boolean, default=False)
    created_at = created_at_col()
