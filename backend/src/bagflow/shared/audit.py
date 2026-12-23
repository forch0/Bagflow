"""Audit writer (doc 11): always write inside the caller's transaction so
no state change can commit without its record."""

from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.contracts.enums import ActorType
from bagflow.modules.system.models import AuditRecord


async def audit(
    session: AsyncSession,
    *,
    actor_type: ActorType,
    actor_id: str | None,
    action: str,
    entity_type: str,
    entity_id: str,
    before: dict | None = None,
    after: dict | None = None,
    reason: str | None = None,
    correlation_id: str | None = None,
) -> AuditRecord:
    record = AuditRecord(
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        before_state=before,
        after_state=after,
        reason=reason,
        correlation_id=correlation_id,
    )
    session.add(record)
    return record
