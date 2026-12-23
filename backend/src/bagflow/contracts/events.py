"""Canonical event envelope (doc 03 §1). This is the wire schema for
ingestion AND the shape persisted as canonical_event attributes."""

from datetime import UTC, datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from bagflow.contracts.enums import (
    BAG_SCOPED_EVENTS,
    FLIGHT_SCOPED_EVENTS,
    Confidence,
    EventType,
)

SCHEMA_VERSION = "1.0"


class EventSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    system: str = Field(min_length=1, max_length=128)
    event_id: str = Field(min_length=1, max_length=256)


class EventEnvelope(BaseModel):
    """Ingested event as received from a source. `ingested_at` is
    server-assigned; a client-supplied value is ignored."""

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(min_length=1, max_length=256)
    event_type: EventType
    schema_version: str = Field(default=SCHEMA_VERSION)
    bag_reference: str | None = Field(default=None, max_length=128)
    journey_reference: str | None = Field(default=None, max_length=128)
    flight_reference: str | None = Field(default=None, max_length=16)
    station: str = Field(min_length=3, max_length=3)
    event_time: datetime
    source: EventSource
    location_reference: str | None = Field(default=None, max_length=128)
    confidence: Confidence = Confidence.SOURCE_CONFIRMED
    attributes: dict[str, Any] = Field(default_factory=dict)
    correlation_id: str | None = Field(default=None, max_length=128)

    @field_validator("station", mode="before")
    @classmethod
    def _upper_station(cls, v: str) -> str:
        return v.upper() if isinstance(v, str) else v

    @field_validator("flight_reference", mode="before")
    @classmethod
    def _normalise_flight(cls, v):
        if isinstance(v, str):
            return v.replace(" ", "").upper()
        return v

    @field_validator("event_time")
    @classmethod
    def _aware_event_time(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("event_time must be timezone-aware (ISO-8601 with offset/Z)")
        return v.astimezone(UTC)

    def required_reference_missing(self) -> bool:
        if self.event_type in BAG_SCOPED_EVENTS and not self.bag_reference:
            return True
        if self.event_type in FLIGHT_SCOPED_EVENTS and not self.flight_reference:
            return True
        return False


class BatchIngestRequest(BaseModel):
    events: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=500)]


class ItemResult(BaseModel):
    source_event_id: str | None
    status: str  # ACCEPTED | DUPLICATE | QUARANTINED
    event_id: str | None = None
    reason: str | None = None


class BatchIngestResponse(BaseModel):
    accepted: int
    rejected: int
    duplicates: int
    results: list[ItemResult]
