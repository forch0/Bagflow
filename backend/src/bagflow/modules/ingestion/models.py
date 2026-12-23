import uuid as _uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from bagflow.contracts.enums import QuarantineReason, ValidationStatus
from bagflow.shared.db import Base
from bagflow.shared.orm import created_at_col, ts, uuid_pk


class RawEvent(Base):
    """Restricted raw-event store pointer. Payload bytes live in the
    object store (spec 04 §3); this row carries metadata + validation state."""

    __tablename__ = "raw_events"
    __table_args__ = (
        sa.UniqueConstraint("source_system_id", "source_event_id", name="uq_raw_source_event"),
    )

    id: Mapped[_uuid.UUID] = uuid_pk()
    source_system_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("source_systems.id"), nullable=False, index=True
    )
    source_event_id: Mapped[str] = mapped_column(sa.String(256), nullable=False)
    received_at: Mapped[datetime] = ts()
    payload_object_key: Mapped[str | None] = mapped_column(sa.String(512), nullable=True)
    validation_status: Mapped[ValidationStatus] = mapped_column(
        sa.Enum(ValidationStatus), nullable=False
    )
    quarantine_reason: Mapped[QuarantineReason | None] = mapped_column(
        sa.Enum(QuarantineReason), nullable=True
    )
    quarantine_detail: Mapped[str | None] = mapped_column(sa.Text, nullable=True)
    processed_at: Mapped[datetime | None] = ts(nullable=True)
    created_at = created_at_col()
