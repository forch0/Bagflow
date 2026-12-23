import uuid as _uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from bagflow.contracts.enums import (
    ActorType,
    CasePriority,
    CaseStatus,
    ResolutionCode,
    TaskStatus,
    TaskType,
)
from bagflow.shared.db import Base
from bagflow.shared.orm import JsonB, created_at_col, ts, updated_at_col, uuid_pk


class RecoveryCase(Base):
    __tablename__ = "recovery_cases"
    __table_args__ = (
        sa.Index(
            "uq_open_case_per_journey", "bag_journey_id", unique=True,
            sqlite_where=sa.text(
                "status NOT IN ('RECOVERED','MISSED_CONNECTION','CLOSED','CANCELLED')"
            ),
            postgresql_where=sa.text(
                "status NOT IN ('RECOVERED','MISSED_CONNECTION','CLOSED','CANCELLED')"
            ),
        ),
    )

    id: Mapped[_uuid.UUID] = uuid_pk()
    case_number: Mapped[str] = mapped_column(sa.String(32), unique=True, nullable=False)
    bag_journey_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("bag_journeys.id"), nullable=False, index=True
    )
    connection_assessment_id: Mapped[_uuid.UUID | None] = mapped_column(
        sa.ForeignKey("connection_assessments.id"), nullable=True
    )
    priority: Mapped[CasePriority] = mapped_column(sa.Enum(CasePriority), nullable=False)
    status: Mapped[CaseStatus] = mapped_column(
        sa.Enum(CaseStatus), default=CaseStatus.OPEN, index=True
    )
    assigned_team_id: Mapped[_uuid.UUID | None] = mapped_column(
        sa.ForeignKey("teams.id"), nullable=True
    )
    assigned_user_id: Mapped[_uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id"), nullable=True
    )
    review_deadline_at: Mapped[datetime | None] = ts(nullable=True)
    opened_at: Mapped[datetime] = ts()
    acknowledged_at: Mapped[datetime | None] = ts(nullable=True)
    resolved_at: Mapped[datetime | None] = ts(nullable=True)
    resolution_code: Mapped[ResolutionCode | None] = mapped_column(
        sa.Enum(ResolutionCode), nullable=True
    )
    verification_event_id: Mapped[_uuid.UUID | None] = mapped_column(
        sa.ForeignKey("canonical_events.id"), nullable=True
    )
    created_at = created_at_col()
    updated_at = updated_at_col()


class RecoveryTask(Base):
    __tablename__ = "recovery_tasks"

    id: Mapped[_uuid.UUID] = uuid_pk()
    recovery_case_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("recovery_cases.id"), nullable=False, index=True
    )
    task_type: Mapped[TaskType] = mapped_column(sa.Enum(TaskType), nullable=False)
    playbook_step_ref: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    external_task_id: Mapped[str | None] = mapped_column(sa.String(128), nullable=True)
    assigned_team_id: Mapped[_uuid.UUID | None] = mapped_column(
        sa.ForeignKey("teams.id"), nullable=True, index=True
    )
    assigned_user_id: Mapped[_uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id"), nullable=True
    )
    status: Mapped[TaskStatus] = mapped_column(
        sa.Enum(TaskStatus), default=TaskStatus.PENDING, index=True
    )
    due_at: Mapped[datetime | None] = ts(nullable=True)
    acknowledge_by_at: Mapped[datetime | None] = ts(nullable=True)
    completed_at: Mapped[datetime | None] = ts(nullable=True)
    completion_evidence_event_id: Mapped[_uuid.UUID | None] = mapped_column(
        sa.ForeignKey("canonical_events.id"), nullable=True
    )
    completion_note: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    created_at = created_at_col()
    updated_at = updated_at_col()


class CaseComment(Base):
    __tablename__ = "case_comments"

    id: Mapped[_uuid.UUID] = uuid_pk()
    recovery_case_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("recovery_cases.id"), nullable=False, index=True
    )
    author_user_id: Mapped[_uuid.UUID | None] = mapped_column(
        sa.ForeignKey("users.id"), nullable=True
    )
    body: Mapped[str] = mapped_column(sa.Text, nullable=False)
    created_at = created_at_col()


class CaseEvent(Base):
    """Operator-facing case timeline (distinct from audit_record)."""

    __tablename__ = "case_events"

    id: Mapped[_uuid.UUID] = uuid_pk()
    recovery_case_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("recovery_cases.id"), nullable=False, index=True
    )
    actor_type: Mapped[ActorType] = mapped_column(sa.Enum(ActorType), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    event_kind: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    detail: Mapped[dict] = mapped_column(JsonB, nullable=False, default=dict)
    created_at = created_at_col()
