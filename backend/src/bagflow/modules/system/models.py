import uuid as _uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from bagflow.contracts.enums import (
    ActorType,
    NotificationChannel,
    NotificationStatus,
)
from bagflow.shared.db import Base
from bagflow.shared.orm import JsonB, created_at_col, ts, uuid_pk


class AuditRecord(Base):
    """Append-only forensic record (doc 11). The app DB role must not hold
    UPDATE/DELETE on this table in real deployments."""

    __tablename__ = "audit_records"
    __table_args__ = (
        sa.Index("ix_audit_entity", "entity_type", "entity_id"),
        sa.Index("ix_audit_created", "created_at"),
    )

    id: Mapped[_uuid.UUID] = uuid_pk()
    actor_type: Mapped[ActorType] = mapped_column(sa.Enum(ActorType), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    action: Mapped[str] = mapped_column(sa.String(96), nullable=False)
    entity_type: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    entity_id: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    before_state: Mapped[dict | None] = mapped_column(JsonB, nullable=True)
    after_state: Mapped[dict | None] = mapped_column(JsonB, nullable=True)
    reason: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(sa.String(128), nullable=True)
    created_at = created_at_col()


class AuditImmutableError(Exception):
    """Raised when code attempts to UPDATE/DELETE an AuditRecord."""


@sa.event.listens_for(AuditRecord, "before_update")
def _audit_no_update(mapper, connection, target) -> None:
    raise AuditImmutableError(
        "audit_records is append-only — UPDATE rejected"
    )


@sa.event.listens_for(AuditRecord, "before_delete")
def _audit_no_delete(mapper, connection, target) -> None:
    raise AuditImmutableError(
        "audit_records is append-only — DELETE rejected"
    )


class OutboxEvent(Base):
    """Transactional outbox (ADR-004): state changes and their downstream
    events commit together; a relay publishes them."""

    __tablename__ = "outbox_events"
    __table_args__ = (sa.Index("ix_outbox_pending", "published_at"),)

    id: Mapped[_uuid.UUID] = uuid_pk()
    aggregate_type: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    aggregate_id: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(sa.String(96), nullable=False)
    payload: Mapped[dict] = mapped_column(JsonB, nullable=False, default=dict)
    published_at: Mapped[datetime | None] = ts(nullable=True)
    created_at = created_at_col()


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = (sa.UniqueConstraint("key", "actor_id", name="uq_idem_key_actor"),)

    id: Mapped[_uuid.UUID] = uuid_pk()
    key: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    actor_id: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    request_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    response: Mapped[dict | None] = mapped_column(JsonB, nullable=True)
    expires_at: Mapped[datetime] = ts()
    created_at = created_at_col()


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[_uuid.UUID] = uuid_pk()
    channel: Mapped[NotificationChannel] = mapped_column(
        sa.Enum(NotificationChannel), nullable=False
    )
    recipient: Mapped[str] = mapped_column(sa.String(256), nullable=False)
    payload: Mapped[dict] = mapped_column(JsonB, nullable=False, default=dict)
    status: Mapped[NotificationStatus] = mapped_column(
        sa.Enum(NotificationStatus), default=NotificationStatus.PENDING
    )
    sent_at: Mapped[datetime | None] = ts(nullable=True)
    created_at = created_at_col()
