"""Notification dispatch (doc 08 §5): Notification rows per dispatch,
LOG channel always on; SSE delivery rides the outbox → stream path."""

import logging
import uuid as _uuid

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.contracts.enums import (
    NotificationChannel,
    NotificationStatus,
    Role,
)
from bagflow.modules.identity.models import User, UserRole
from bagflow.modules.system.models import Notification
from bagflow.shared.clock import get_clock

log = logging.getLogger(__name__)


async def notify(
    session: AsyncSession,
    *,
    kind: str,
    recipients: list[str],
    payload: dict,
) -> int:
    """Write a LOG-channel notification per recipient. Returns count."""
    now = get_clock().now()
    for recipient in recipients:
        session.add(Notification(
            channel=NotificationChannel.LOG,
            recipient=recipient,
            payload={"kind": kind, **payload},
            status=NotificationStatus.SENT,
            sent_at=now,
        ))
        log.info(
            "notification",
            extra={"correlation_id": f"{kind}:{recipient}"},
        )
    return len(recipients)


async def recipients_by_role(
    session: AsyncSession,
    *,
    roles: set[Role],
    station_id: _uuid.UUID | None,
    user_ids: set[_uuid.UUID] | None = None,
) -> list[str]:
    """Escalation-chain recipients (doc 08 §5): users holding any of the
    given roles scoped to this station (or unscoped)."""
    q = (
        sa.select(User.id, User.email)
        .join(UserRole, UserRole.user_id == User.id)
        .where(UserRole.role.in_(list(roles)))
    )
    if station_id is not None:
        q = q.where(
            sa.or_(
                UserRole.scope_station_id == station_id,
                UserRole.scope_station_id.is_(None),
            )
        )
    if user_ids:
        q = q.where(User.id.in_(list(user_ids)))
    rows = (await session.execute(q)).all()
    return [r[1] for r in rows]
