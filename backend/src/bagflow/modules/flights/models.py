import uuid as _uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from bagflow.contracts.enums import EntityStatus, FlightStatus
from bagflow.shared.db import Base
from bagflow.shared.orm import JsonB, created_at_col, ts, updated_at_col, uuid_pk


class Flight(Base):
    __tablename__ = "flights"
    __table_args__ = (
        sa.Index("ix_flight_number_departure", "flight_number", "scheduled_departure_at"),
    )

    id: Mapped[_uuid.UUID] = uuid_pk()
    flight_number: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    operating_carrier: Mapped[str] = mapped_column(sa.String(8), nullable=False)
    origin_station_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("stations.id"), nullable=False
    )
    destination_station_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("stations.id"), nullable=False
    )
    scheduled_departure_at: Mapped[datetime] = ts()
    estimated_departure_at: Mapped[datetime | None] = ts(nullable=True)
    actual_departure_at: Mapped[datetime | None] = ts(nullable=True)
    scheduled_arrival_at: Mapped[datetime | None] = ts(nullable=True)
    estimated_arrival_at: Mapped[datetime | None] = ts(nullable=True)
    actual_arrival_at: Mapped[datetime | None] = ts(nullable=True)
    flight_status: Mapped[FlightStatus] = mapped_column(
        sa.Enum(FlightStatus), default=FlightStatus.SCHEDULED
    )
    baggage_cutoff_at: Mapped[datetime | None] = ts(nullable=True)
    version: Mapped[int] = mapped_column(sa.Integer, default=1)
    created_at = created_at_col()
    updated_at = updated_at_col()


class StationProcessConfig(Base):
    __tablename__ = "station_process_config"

    id: Mapped[_uuid.UUID] = uuid_pk()
    station_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("stations.id"), unique=True, nullable=False
    )
    min_connection_time_min: Mapped[int] = mapped_column(sa.Integer, default=45)
    bag_cutoff_before_dep_min: Mapped[int] = mapped_column(sa.Integer, default=30)
    transfer_milestone_windows: Mapped[dict] = mapped_column(JsonB, nullable=False, default=dict)
    risk_thresholds: Mapped[dict] = mapped_column(JsonB, nullable=False, default=dict)
    escalation_policy: Mapped[dict] = mapped_column(JsonB, nullable=False, default=dict)
    version: Mapped[int] = mapped_column(sa.Integer, default=1)
    created_at = created_at_col()
    updated_at = updated_at_col()


class Playbook(Base):
    __tablename__ = "playbooks"
    __table_args__ = (sa.UniqueConstraint("station_id", "name", "version", name="uq_playbook"),)

    id: Mapped[_uuid.UUID] = uuid_pk()
    station_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("stations.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    version: Mapped[int] = mapped_column(sa.Integer, default=1)
    definition: Mapped[dict] = mapped_column(JsonB, nullable=False, default=dict)
    status: Mapped[EntityStatus] = mapped_column(
        sa.Enum(EntityStatus), default=EntityStatus.ACTIVE
    )
    created_at = created_at_col()
    updated_at = updated_at_col()
