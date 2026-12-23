"""Analytics endpoints (docs 09 §8, 12). Scope-honoured; every response
carries data_coverage."""

import uuid as _uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.modules.analytics import service
from bagflow.modules.identity.auth import Principal, require
from bagflow.shared.db import get_session

router = APIRouter(prefix="/api/v1/analytics", tags=["analytics"])

AnalyticsView = Depends(require("analytics:view"))


def _ts(value: str | None) -> datetime | None:
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt


def _scoped(principal: Principal) -> set | None:
    """Caller scope → station set; None means unscoped (admin)."""
    scopes = principal.scoped_station_ids()
    return None if None in scopes else scopes


@router.get("/transfer-performance")
async def transfer_performance(
    session: AsyncSession = Depends(get_session),
    principal: Principal = AnalyticsView,
    from_: str | None = Query(default=None, alias="from"),
    to: str | None = None,
    station_id: _uuid.UUID | None = None,
    flight_id: _uuid.UUID | None = None,
) -> dict:
    stations = {station_id} if station_id else _scoped(principal)
    return await service.transfer_performance(
        session,
        start=_ts(from_), end=_ts(to),
        station_ids=stations, flight_id=flight_id,
    )


@router.get("/recovery-performance")
async def recovery_performance(
    session: AsyncSession = Depends(get_session),
    principal: Principal = AnalyticsView,
    from_: str | None = Query(default=None, alias="from"),
    to: str | None = None,
) -> dict:
    return await service.recovery_performance(
        session, start=_ts(from_), end=_ts(to),
        station_ids=_scoped(principal),
    )


@router.get("/event-quality")
async def event_quality(
    session: AsyncSession = Depends(get_session),
    principal: Principal = AnalyticsView,
    from_: str | None = Query(default=None, alias="from"),
    to: str | None = None,
) -> dict:
    return await service.event_quality(
        session, start=_ts(from_), end=_ts(to)
    )


@router.get("/handoff-latency")
async def handoff_latency(
    session: AsyncSession = Depends(get_session),
    principal: Principal = AnalyticsView,
    from_: str | None = Query(default=None, alias="from"),
    to: str | None = None,
    station_id: _uuid.UUID | None = None,
    period: str = Query(default="day", pattern="^(day|week)$"),
) -> dict:
    stations = {station_id} if station_id else _scoped(principal)
    return await service.handoff_latency(
        session, start=_ts(from_), end=_ts(to),
        station_ids=stations, period=period,
    )


@router.get("/risk-performance")
async def risk_performance(
    session: AsyncSession = Depends(get_session),
    principal: Principal = AnalyticsView,
    from_: str | None = Query(default=None, alias="from"),
    to: str | None = None,
) -> dict:
    return await service.risk_performance(
        session, start=_ts(from_), end=_ts(to),
        station_ids=_scoped(principal),
    )
