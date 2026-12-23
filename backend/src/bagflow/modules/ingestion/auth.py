"""Source credential auth (doc 04 §4): Bearer token → registered active SourceSystem."""

import sqlalchemy as sa
from fastapi import Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.contracts.enums import EntityStatus
from bagflow.modules.integrations.models import SourceSystem
from bagflow.shared.db import get_session
from bagflow.shared.errors import ApiError
from bagflow.shared.security import hash_token


async def get_source(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
) -> SourceSystem:
    if not authorization or not authorization.startswith("Bearer "):
        raise ApiError(401, "UNAUTHENTICATED", "Bearer source token required")
    token = authorization.removeprefix("Bearer ").strip()
    source = (
        await session.execute(
            sa.select(SourceSystem).where(SourceSystem.token_hash == hash_token(token))
        )
    ).scalar_one_or_none()
    if source is None:
        raise ApiError(401, "UNAUTHENTICATED", "Unknown source token")
    if source.status != EntityStatus.ACTIVE:
        raise ApiError(401, "UNAUTHENTICATED", "Source is not active")
    return source
