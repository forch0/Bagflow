"""Ingestion pipeline (doc 04 §2-3): validate envelope → persist raw →
publish to broker. Per-item failures never fail the batch."""

import json
import logging
from typing import Any

import sqlalchemy as sa
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.contracts.enums import QuarantineReason, ValidationStatus
from bagflow.contracts.events import SCHEMA_VERSION, EventEnvelope, ItemResult
from bagflow.modules.identity.models import Station
from bagflow.modules.ingestion.models import RawEvent
from bagflow.modules.integrations.models import SourceSystem
from bagflow.shared.broker import TOPIC_RAW, EventBroker
from bagflow.shared.clock import get_clock
from bagflow.shared.payload_store import PayloadStore, object_key

log = logging.getLogger(__name__)


class IntakeValidator:
    """Cheap synchronous checks run before a raw event is accepted (04 §3.1)."""

    def __init__(self, stations: dict[str, Station], *, skew_seconds: int = 60):
        self._stations = stations
        self._skew = skew_seconds

    @classmethod
    async def load(cls, session: AsyncSession, *, skew_seconds: int = 60) -> "IntakeValidator":
        rows = (await session.execute(sa.select(Station))).scalars().all()
        return cls({s.airport_code: s for s in rows}, skew_seconds=skew_seconds)

    def validate(self, raw_item: dict[str, Any], source: SourceSystem) -> tuple[
        EventEnvelope | None, QuarantineReason | None, str | None
    ]:
        try:
            env = EventEnvelope.model_validate(raw_item)
        except ValidationError as e:
            reason = (
                QuarantineReason.MALFORMED_PAYLOAD
                if not isinstance(raw_item, dict) or "event_type" not in raw_item
                else QuarantineReason.INVALID_SCHEMA
            )
            return None, reason, e.errors()[0]["msg"] if e.errors() else "invalid"

        if env.source.system != source.name:
            return None, QuarantineReason.UNREGISTERED_SOURCE, (
                f"source.system '{env.source.system}' does not match "
                f"authenticated source '{source.name}'"
            )
        if env.station not in self._stations:
            return None, QuarantineReason.UNKNOWN_STATION, env.station
        if not env.schema_version.startswith("1."):
            return None, QuarantineReason.INVALID_SCHEMA, (
                f"unsupported schema_version {env.schema_version}; supported: {SCHEMA_VERSION}"
            )
        if env.required_reference_missing():
            return None, QuarantineReason.INVALID_SCHEMA, (
                f"{env.event_type} requires its scope reference"
            )
        now = get_clock().now()
        if (env.event_time - now).total_seconds() > self._skew:
            return None, QuarantineReason.FUTURE_EVENT_TIME, str(env.event_time)
        return env, None, None


async def ingest_item(
    session: AsyncSession,
    store: PayloadStore,
    broker: EventBroker,
    *,
    source: SourceSystem,
    raw_item: dict[str, Any],
    validator: IntakeValidator,
) -> ItemResult:
    """Persist raw payload, dedup by (source, source_event_id), publish."""
    env, reason, detail = validator.validate(raw_item, source)

    source_event_id = (
        env.source.event_id if env else str(raw_item.get("source", {}).get("event_id", ""))
    )
    if not source_event_id:
        source_event_id = f"malformed-{object_key('x', json.dumps(raw_item, default=str), b'')[:8]}"

    # dedup pre-check (the unique constraint remains as a race backstop)
    exists = await session.scalar(
        sa.select(RawEvent.id).where(
            RawEvent.source_system_id == source.id,
            RawEvent.source_event_id == source_event_id,
        )
    )
    if exists is not None:
        return ItemResult(source_event_id=source_event_id, status="DUPLICATE")

    payload_bytes = json.dumps(raw_item, default=str).encode()
    key = object_key(str(source.id), source_event_id, payload_bytes)
    await store.put(key, payload_bytes)

    raw = RawEvent(
        source_system_id=source.id,
        source_event_id=source_event_id,
        received_at=get_clock().now(),
        payload_object_key=key,
        validation_status=(
            ValidationStatus.QUARANTINED if reason else ValidationStatus.ACCEPTED
        ),
        quarantine_reason=reason,
        quarantine_detail=detail,
    )
    session.add(raw)
    try:
        await session.flush()
    except sa.exc.IntegrityError:
        # concurrent duplicate delivery: unwind the whole transaction so
        # the session is usable again, then report the replay
        await session.rollback()
        return ItemResult(source_event_id=source_event_id, status="DUPLICATE")

    if reason:
        log.warning(
            "event quarantined",
            extra={
                "source_id": str(source.id),
                "correlation_id": env.correlation_id if env else None,
            },
        )
        return ItemResult(
            source_event_id=source_event_id, status="QUARANTINED", reason=reason.value
        )

    assert env is not None
    await broker.publish(
        TOPIC_RAW,
        key=str(source.id),
        payload={"raw_event_id": str(raw.id), "envelope": env.model_dump(mode="json")},
        headers={"correlation_id": env.correlation_id or ""},
    )
    return ItemResult(
        source_event_id=source_event_id, status="ACCEPTED", event_id=env.event_id
    )


async def ingest_batch(
    session: AsyncSession,
    store: PayloadStore,
    broker: EventBroker,
    *,
    source: SourceSystem,
    items: list[dict[str, Any]],
    skew_seconds: int,
) -> list[ItemResult]:
    validator = await IntakeValidator.load(session, skew_seconds=skew_seconds)
    # callers may hand us a detached instance (tests); re-bind so mutations
    # like last_event_at are tracked and lazy attrs can't expire mid-batch
    source = await session.get(SourceSystem, source.id) or source
    results: list[ItemResult] = []
    from bagflow.shared import metrics

    for item in items:
        result = await ingest_item(
            session, store, broker, source=source, raw_item=item, validator=validator
        )
        await session.commit()
        metrics.EVENTS_INGESTED.labels(result.status).inc()
        results.append(result)
    source.last_event_at = get_clock().now()
    await session.commit()
    return results
