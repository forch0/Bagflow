"""Idempotency-key handling for mutating commands (spec 09 §1)."""

import hashlib
import json
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.modules.system.models import IdempotencyKey
from bagflow.shared.clock import utcnow
from bagflow.shared.errors import conflict

IDEMPOTENCY_TTL = timedelta(hours=24)


def request_hash(payload: object) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode()
    ).hexdigest()


class IdempotentResult:
    def __init__(self, replayed: bool, response: dict | None):
        self.replayed = replayed
        self.response = response


async def begin(
    session: AsyncSession, *, key: str, actor_id: str, payload: object
) -> IdempotentResult:
    """Check an idempotency key. Returns a replay result if seen before;
    raises 409 if the same key was used with a different request."""
    row = (
        await session.execute(
            select(IdempotencyKey).where(
                IdempotencyKey.key == key, IdempotencyKey.actor_id == actor_id
            )
        )
    ).scalar_one_or_none()
    if row is None:
        return IdempotentResult(replayed=False, response=None)
    if row.request_hash != request_hash(payload):
        raise conflict(
            "IDEMPOTENCY_CONFLICT",
            "Idempotency-Key was already used with a different request.",
        )
    return IdempotentResult(replayed=True, response=row.response)


async def store(
    session: AsyncSession, *, key: str, actor_id: str, payload: object, response: dict
) -> None:
    session.add(
        IdempotencyKey(
            key=key,
            actor_id=actor_id,
            request_hash=request_hash(payload),
            response=response,
            expires_at=utcnow() + IDEMPOTENCY_TTL,
        )
    )
