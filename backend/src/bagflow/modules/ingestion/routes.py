"""Ingestion + integration-health endpoints (docs 04, 09 §3)."""

import uuid
from typing import Any

import sqlalchemy as sa
from fastapi import APIRouter, Body, Depends, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.contracts.enums import ActorType, SourceHealth, ValidationStatus
from bagflow.contracts.events import BatchIngestResponse, ItemResult
from bagflow.modules.identity.auth import require
from bagflow.modules.ingestion.auth import get_source
from bagflow.modules.ingestion.models import RawEvent
from bagflow.modules.ingestion.service import ingest_batch
from bagflow.modules.integrations.models import SourceSystem
from bagflow.shared import pagination
from bagflow.shared.broker import TOPIC_RAW, get_broker
from bagflow.shared.config import get_settings
from bagflow.shared.db import get_session
from bagflow.shared.payload_store import get_payload_store

router = APIRouter(prefix="/api/v1/integrations", tags=["integrations"])

Reprocess = Depends(require("integrations:reprocess"))
IntegrationsView = Depends(require("integrations:view"))


@router.post("/events", status_code=202, response_model=BatchIngestResponse)
async def ingest_events(
    request: Request,
    body: Any = Body(...),
    source: SourceSystem = Depends(get_source),
    session: AsyncSession = Depends(get_session),
) -> BatchIngestResponse:
    """Accept a single event object or {"events": [...]} batch."""
    if isinstance(body, dict) and "events" in body:
        items = body["events"]
    elif isinstance(body, dict):
        items = [body]
    else:
        items = body if isinstance(body, list) else []
    if not items or len(items) > get_settings().ingestion_batch_max:
        from bagflow.shared.errors import bad_request

        raise bad_request(
            "INVALID_BATCH",
            f"Provide 1..{get_settings().ingestion_batch_max} events",
        )

    # per-source token bucket (04 §4): 100 events/s sustained, burst 500
    if get_settings().rate_limit_enabled:
        from bagflow.shared.ratelimit import get_rate_limiter

        s = get_settings()
        get_rate_limiter().check_bucket(
            f"src:{source.id}",
            rate_per_s=s.rate_limit_source_events_per_second,
            burst=s.rate_limit_source_burst,
            cost=len(items),
        )

    results = await ingest_batch(
        session,
        get_payload_store(),
        get_broker(),
        source=source,
        items=items,
        skew_seconds=get_settings().ingestion_clock_skew_seconds,
    )
    return BatchIngestResponse(
        accepted=sum(1 for r in results if r.status == "ACCEPTED"),
        rejected=sum(1 for r in results if r.status == "QUARANTINED"),
        duplicates=sum(1 for r in results if r.status == "DUPLICATE"),
        results=results,
    )


@router.post("/import", status_code=202, response_model=BatchIngestResponse)
async def import_events(
    file: UploadFile,
    source: SourceSystem = Depends(get_source),
    session: AsyncSession = Depends(get_session),
) -> BatchIngestResponse:
    """Bulk catch-up import (04 §1): a source uploads a JSON or CSV file;
    each row is stamped `replay: true` and fed through the same pipeline."""
    from bagflow.modules.ingestion.importer import parse_import_file
    from bagflow.shared.errors import bad_request

    content = await file.read()
    try:
        items = parse_import_file(
            file.filename or "import.json", content, source_name=source.name
        )
    except ValueError as e:
        raise bad_request("INVALID_IMPORT_FILE", str(e)) from e
    if not items or len(items) > get_settings().import_max_rows:
        raise bad_request(
            "INVALID_BATCH",
            f"Provide 1..{get_settings().import_max_rows} events",
        )

    if get_settings().rate_limit_enabled:
        from bagflow.shared.ratelimit import get_rate_limiter

        s = get_settings()
        get_rate_limiter().check_bucket(
            f"src:{source.id}",
            rate_per_s=s.rate_limit_source_events_per_second,
            burst=s.rate_limit_source_burst,
            cost=len(items),
        )

    results = await ingest_batch(
        session,
        get_payload_store(),
        get_broker(),
        source=source,
        items=items,
        skew_seconds=get_settings().ingestion_clock_skew_seconds,
    )
    return BatchIngestResponse(
        accepted=sum(1 for r in results if r.status == "ACCEPTED"),
        rejected=sum(1 for r in results if r.status == "QUARANTINED"),
        duplicates=sum(1 for r in results if r.status == "DUPLICATE"),
        results=results,
    )


@router.get("/sources")
async def list_sources(
    session: AsyncSession = Depends(get_session),
    principal=IntegrationsView,
) -> dict:
    rows = (await session.execute(sa.select(SourceSystem))).scalars().all()
    return {
        "items": [
            {
                "id": str(s.id),
                "name": s.name,
                "source_type": s.source_type,
                "status": s.status,
                "last_event_at": s.last_event_at,
                "health": _health(s),
            }
            for s in rows
        ]
    }


@router.get("/sources/{source_id}/health")
async def source_health(
    source_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    principal=IntegrationsView,
) -> dict:
    from bagflow.shared.errors import not_found

    source = (
        await session.execute(
            sa.select(SourceSystem).where(SourceSystem.id == source_id)
        )
    ).scalar_one_or_none()
    if source is None:
        raise not_found("SOURCE_NOT_FOUND", f"source {source_id}")

    received = (
        await session.execute(
            sa.select(sa.func.count()).select_from(RawEvent).where(
                RawEvent.source_system_id == source.id
            )
        )
    ).scalar_one()
    quarantined = (
        await session.execute(
            sa.select(sa.func.count()).select_from(RawEvent).where(
                RawEvent.source_system_id == source.id,
                RawEvent.validation_status == ValidationStatus.QUARANTINED,
            )
        )
    ).scalar_one()
    return {
        "source_id": str(source.id),
        "name": source.name,
        "health_status": _health(source),
        "last_event_at": source.last_event_at,
        "last_error_at": source.last_error_at,
        "events_received": received,
        "quarantined": quarantined,
        "quarantine_rate": (quarantined / received) if received else 0.0,
    }


@router.get("/quarantine")
async def list_quarantine(
    session: AsyncSession = Depends(get_session),
    principal=IntegrationsView,
    reason: str | None = None,
    source: uuid.UUID | None = None,
    cursor: str | None = None,
    limit: int | None = None,
) -> dict:
    """Paged, filter by reason/source (09 §3)."""
    q = sa.select(RawEvent).where(
        RawEvent.validation_status == ValidationStatus.QUARANTINED
    )
    if reason:
        from bagflow.contracts.enums import QuarantineReason

        q = q.where(RawEvent.quarantine_reason == QuarantineReason(reason))
    if source:
        q = q.where(RawEvent.source_system_id == source)
    lim = pagination.clamp_limit(limit)
    q = pagination.apply_cursor(
        q, RawEvent.received_at, RawEvent.id, cursor, desc=True
    )
    rows = (await session.execute(q.limit(lim + 1))).scalars().all()
    return pagination.page_envelope(
        rows, lim, _quarantine_view, sort_key=lambda r: r.received_at
    )


def _quarantine_view(r: RawEvent) -> dict:
    return {
        "id": str(r.id),
        "source_system_id": str(r.source_system_id),
        "source_event_id": r.source_event_id,
        "received_at": r.received_at,
        "reason": r.quarantine_reason,
        "detail": r.quarantine_detail,
    }


@router.post("/quarantine/{raw_event_id}/reprocess", status_code=202)
async def reprocess_quarantined(
    raw_event_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    principal=Reprocess,
) -> dict:
    """Admin reprocess (09 §3): clear the quarantine and requeue the raw
    event through the normal pipeline — fixes land as new events too."""
    raw = await session.get(RawEvent, raw_event_id)
    if raw is None:
        from bagflow.shared.errors import not_found

        raise not_found("RAW_EVENT_NOT_FOUND", f"raw event {raw_event_id}")
    if raw.validation_status != ValidationStatus.QUARANTINED:
        from bagflow.shared.errors import conflict

        raise conflict(
            "NOT_QUARANTINED", "only quarantined events can be reprocessed"
        )
    raw.validation_status = ValidationStatus.ACCEPTED
    raw.quarantine_reason = None
    raw.quarantine_detail = None
    raw.processed_at = None
    from bagflow.shared import audit

    await audit.audit(
        session,
        actor_type=ActorType.USER,
        actor_id=str(principal.id),
        action="QUARANTINE_REPROCESSED",
        entity_type="RawEvent",
        entity_id=str(raw.id),
        after={"source_event_id": raw.source_event_id},
    )
    await session.commit()
    await get_broker().publish(
        TOPIC_RAW,
        key=str(raw.source_system_id),
        payload={"raw_event_id": str(raw.id)},
    )
    return {"status": "requeued", "raw_event_id": str(raw.id)}


def _health(source: SourceSystem) -> str:
    """Coarse health rollup; lag/quarantine detail lives on the health endpoint."""
    from bagflow.shared.clock import get_clock

    if source.status.value != "ACTIVE":
        return SourceHealth.DOWN.value
    if source.last_event_at is None:
        return SourceHealth.STALE.value
    stale_after = get_settings().source_stale_after_minutes * 60
    age = (get_clock().now() - source.last_event_at).total_seconds()
    if age > stale_after:
        return SourceHealth.STALE.value
    return SourceHealth.HEALTHY.value


__all__ = ["router", "ItemResult"]
