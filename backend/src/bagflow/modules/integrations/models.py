import uuid as _uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from bagflow.contracts.enums import EntityStatus, SourceType
from bagflow.shared.db import Base
from bagflow.shared.orm import JsonB, created_at_col, ts, updated_at_col, uuid_pk


class SourceSystem(Base):
    __tablename__ = "source_systems"

    id: Mapped[_uuid.UUID] = uuid_pk()
    organisation_id: Mapped[_uuid.UUID | None] = mapped_column(
        sa.ForeignKey("organisations.id"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(sa.String(120), unique=True, nullable=False)
    source_type: Mapped[SourceType] = mapped_column(sa.Enum(SourceType), nullable=False)
    status: Mapped[EntityStatus] = mapped_column(
        sa.Enum(EntityStatus), default=EntityStatus.ACTIVE
    )
    token_hash: Mapped[str | None] = mapped_column(sa.String(64), nullable=True, index=True)
    last_event_at: Mapped[datetime | None] = ts(nullable=True)
    last_error_at: Mapped[datetime | None] = ts(nullable=True)
    config: Mapped[dict] = mapped_column(JsonB, nullable=False, default=dict)
    created_at = created_at_col()
    updated_at = updated_at_col()
