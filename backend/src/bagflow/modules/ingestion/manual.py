"""Manual operational events (doc 04 §4, 09 §3): a user-entered update
goes through the identical ingest → normalise → project → assess
pipeline as any machine feed, flagged `manual` + `entered_by` so the
provenance is never ambiguous."""

import uuid as _uuid

import sqlalchemy as sa
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.contracts.enums import SourceType
from bagflow.modules.identity.auth import Principal, require
from bagflow.modules.ingestion.service import ingest_batch
from bagflow.modules.integrations.models import SourceSystem
from bagflow.shared.broker import get_broker
from bagflow.shared.db import get_session
from bagflow.shared.payload_store import get_payload_store
from bagflow.shared.ratelimit import user_rate_limit

router = APIRouter(prefix="/api/v1/events", tags=["events"])

EventsManual = Depends(require("events:manual"))

# stricter bucket on manual events (09 §11): 30/min per user
StrictLimit = Depends(user_rate_limit())

MANUAL_SOURCE_NAME = "manual_entry"


class ManualEventBody(BaseModel):
    event_type: str
    bag_reference: str | None = None
    flight_reference: str | None = None
    station: str
    event_time: str
    location_reference: str | None = None
    attributes: dict = {}
    note: str | None = None


async def _manual_source(
    session: AsyncSession, org_id: _uuid.UUID
) -> SourceSystem:
    """Single lazily-provisioned MANUAL source per deployment."""
    src = (
        await session.execute(
            sa.select(SourceSystem).where(
                SourceSystem.name == MANUAL_SOURCE_NAME
            )
        )
    ).scalar_one_or_none()
    if src is None:
        src = SourceSystem(
            organisation_id=org_id,
            name=MANUAL_SOURCE_NAME,
            source_type=SourceType.MANUAL,
            token_hash="manual",
        )
        session.add(src)
        await session.flush()
    return src


@router.post("/manual", status_code=202)
async def manual_event(
    body: ManualEventBody,
    session: AsyncSession = Depends(get_session),
    _limit: None = StrictLimit,
    principal: Principal = EventsManual,
) -> dict:
    """User-entered operational update (Controller/Supervisor/Manager+)."""
    import secrets
    from datetime import UTC, datetime

    event_time = datetime.fromisoformat(
        body.event_time.replace("Z", "+00:00")
    )
    source = await _manual_source(session, principal.user.organisation_id)
    item = {
        "event_id": f"manual-{secrets.token_hex(8)}",
        "event_type": body.event_type,
        "schema_version": "1.0",
        "bag_reference": body.bag_reference,
        "flight_reference": body.flight_reference,
        "station": body.station,
        "event_time": event_time.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "source": {
            "system": MANUAL_SOURCE_NAME,
            "event_id": f"manual-{secrets.token_hex(8)}",
        },
        "location_reference": body.location_reference,
        "confidence": "SOURCE_CONFIRMED",
        "attributes": {
            **body.attributes,
            "manual": True,
            "entered_by": str(principal.id),
            "note": body.note,
        },
    }
    results = await ingest_batch(
        session,
        get_payload_store(),
        get_broker(),
        source=source,
        items=[item],
        skew_seconds=86400,  # operators enter events from the recent past
    )
    await session.commit()
    r = results[0]
    return {
        "status": r.status,
        "event_id": item["event_id"],
        "reason": r.reason,
    }
