import uuid as _uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from bagflow.contracts.enums import (
    Confidence,
    DataQuality,
    EventType,
    JourneyStatus,
)
from bagflow.shared.db import Base
from bagflow.shared.orm import JsonB, created_at_col, ts, updated_at_col, uuid_pk


class Bag(Base):
    __tablename__ = "bags"

    id: Mapped[_uuid.UUID] = uuid_pk()
    bag_tag_reference: Mapped[str] = mapped_column(
        sa.String(128), unique=True, nullable=False  # sensitive — masked in logs
    )
    journey_reference: Mapped[str | None] = mapped_column(sa.String(128), nullable=True)
    origin_station_id: Mapped[_uuid.UUID | None] = mapped_column(
        sa.ForeignKey("stations.id"), nullable=True
    )
    final_destination: Mapped[str | None] = mapped_column(sa.String(8), nullable=True)
    created_at = created_at_col()


class BagJourney(Base):
    __tablename__ = "bag_journeys"
    __table_args__ = (
        sa.UniqueConstraint("bag_id", "inbound_flight_id", "outbound_flight_id",
                            name="uq_journey_connection"),
    )

    id: Mapped[_uuid.UUID] = uuid_pk()
    bag_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("bags.id"), nullable=False, index=True
    )
    inbound_flight_id: Mapped[_uuid.UUID | None] = mapped_column(
        sa.ForeignKey("flights.id"), nullable=True
    )
    outbound_flight_id: Mapped[_uuid.UUID | None] = mapped_column(
        sa.ForeignKey("flights.id"), nullable=True, index=True
    )
    transfer_station_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("stations.id"), nullable=False
    )
    journey_status: Mapped[JourneyStatus] = mapped_column(
        sa.Enum(JourneyStatus), default=JourneyStatus.EXPECTED, index=True
    )
    last_confirmed_event_id: Mapped[_uuid.UUID | None] = mapped_column(
        sa.Uuid, nullable=True
    )
    expected_next_event_type: Mapped[EventType | None] = mapped_column(
        sa.Enum(EventType), nullable=True
    )
    data_quality: Mapped[DataQuality] = mapped_column(
        sa.Enum(DataQuality), default=DataQuality.GOOD
    )
    quality_flags: Mapped[list] = mapped_column(JsonB, nullable=False, default=list)
    opened_at: Mapped[datetime] = ts()
    closed_at: Mapped[datetime | None] = ts(nullable=True)
    created_at = created_at_col()
    updated_at = updated_at_col()


class CanonicalEvent(Base):
    """Immutable, append-only (invariant 02 §8.1). Corrections arrive as new
    rows linked via supersedes_event_id — never updates/deletes."""

    __tablename__ = "canonical_events"
    __table_args__ = (
        sa.Index("ix_ce_journey_time", "bag_journey_id", "event_time"),
        sa.Index("ix_ce_flight_time", "flight_id", "event_time"),
        sa.Index("ix_ce_type_time", "event_type", "event_time"),
        sa.UniqueConstraint("raw_event_id", name="uq_canonical_raw"),
    )

    id: Mapped[_uuid.UUID] = uuid_pk()
    raw_event_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("raw_events.id"), nullable=False
    )
    bag_journey_id: Mapped[_uuid.UUID | None] = mapped_column(
        sa.ForeignKey("bag_journeys.id"), nullable=True
    )
    bag_id: Mapped[_uuid.UUID | None] = mapped_column(
        sa.ForeignKey("bags.id"), nullable=True, index=True
    )
    event_type: Mapped[EventType] = mapped_column(sa.Enum(EventType), nullable=False)
    event_time: Mapped[datetime] = ts()
    ingested_at: Mapped[datetime] = ts()
    station_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("stations.id"), nullable=False
    )
    flight_id: Mapped[_uuid.UUID | None] = mapped_column(
        sa.ForeignKey("flights.id"), nullable=True
    )
    location_reference: Mapped[str | None] = mapped_column(sa.String(128), nullable=True)
    confidence: Mapped[Confidence] = mapped_column(sa.Enum(Confidence), nullable=False)
    supersedes_event_id: Mapped[_uuid.UUID | None] = mapped_column(sa.Uuid, nullable=True)
    is_correction: Mapped[bool] = mapped_column(sa.Boolean, default=False)
    attributes: Mapped[dict] = mapped_column(JsonB, nullable=False, default=dict)
    schema_version: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    source_system_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("source_systems.id"), nullable=False
    )
    source_event_id: Mapped[str] = mapped_column(sa.String(256), nullable=False)
    bag_reference: Mapped[str | None] = mapped_column(sa.String(128), nullable=True, index=True)
    flight_reference: Mapped[str | None] = mapped_column(sa.String(16), nullable=True, index=True)
    created_at = created_at_col()
