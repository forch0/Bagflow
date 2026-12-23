"""Portable column helpers: schema runs on Postgres (prod) and SQLite
(tests) via SQLAlchemy type variants."""

from datetime import UTC, datetime
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from bagflow.shared.clock import utcnow
from bagflow.shared.ids import new_id

JsonB = sa.JSON().with_variant(JSONB, "postgresql")


class UTCDateTime(TypeDecorator):
    """DateTime that always returns tz-aware UTC — SQLite stores naive
    datetimes, Postgres keeps offsets; this normalises reads to UTC."""

    impl = sa.DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is not None:
            return value.astimezone(UTC)
        return value

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


def uuid_pk() -> Mapped[UUID]:
    return mapped_column(sa.Uuid, primary_key=True, default=new_id)


def ts(nullable: bool = False, **kw) -> Mapped[datetime]:
    return mapped_column(UTCDateTime, nullable=nullable, **kw)


def created_at_col() -> Mapped[datetime]:
    return mapped_column(
        UTCDateTime, nullable=False, default=utcnow,
        server_default=sa.func.now(),
    )


def updated_at_col() -> Mapped[datetime]:
    return mapped_column(
        UTCDateTime, nullable=False, default=utcnow,
        onupdate=utcnow, server_default=sa.func.now(),
    )
