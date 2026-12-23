"""Transactional outbox emitter (ADR-004). Call within the same session
as the state change; the worker relay publishes and marks published_at."""

from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.modules.system.models import OutboxEvent


async def emit(
    session: AsyncSession,
    *,
    aggregate_type: str,
    aggregate_id: str,
    event_type: str,
    payload: dict,
) -> OutboxEvent:
    event = OutboxEvent(
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        event_type=event_type,
        payload=payload,
    )
    session.add(event)
    return event
