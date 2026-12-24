"""Flight read endpoints (doc 09 §4): list filters, detail,
transfer-summary aggregate, grouped recovery cases."""

import uuid
from datetime import timedelta

import sqlalchemy as sa
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.contracts.enums import (
    TERMINAL_CASE_STATUSES,
    EventType,
    JourneyStatus,
    RiskCategory,
    SourceHealth,
)
from bagflow.modules.cases.models import RecoveryCase
from bagflow.modules.flights.models import Flight
from bagflow.modules.identity.auth import Principal, require
from bagflow.modules.ingestion.models import RawEvent
from bagflow.modules.integrations.models import SourceSystem
from bagflow.modules.journey.models import BagJourney, CanonicalEvent
from bagflow.modules.risk.models import ConnectionAssessment
from bagflow.shared import pagination
from bagflow.shared.clock import get_clock
from bagflow.shared.db import get_session
from bagflow.shared.errors import not_found

router = APIRouter(prefix="/api/v1/flights", tags=["flights"])

OpsView = Depends(require("cases:view"))

HIGH_PLUS = [RiskCategory.HIGH, RiskCategory.CRITICAL]


def _scope_ids(principal: Principal) -> set | None:
    """None → unscoped (org-wide); else the set of station ids."""
    scopes = principal.scoped_station_ids()
    return None if None in scopes else scopes


def _flight_guard(principal: Principal, flight: Flight) -> None:
    """Visible if either endpoint is in scope; 404, not 403 (doc 10 §4)."""
    scopes = _scope_ids(principal)
    if scopes is not None and not (
        {flight.origin_station_id, flight.destination_station_id} & scopes
    ):
        raise not_found("FLIGHT_NOT_FOUND", f"flight {flight.id} not found")


@router.get("")
async def list_flights(
    session: AsyncSession = Depends(get_session),
    principal: Principal = OpsView,
    station: uuid.UUID | None = None,
    status: str | None = None,
    window_hours: int | None = None,
    has_risk: bool | None = None,
    cursor: str | None = None,
    limit: int | None = None,
) -> dict:
    """Filters per doc 09 §4: station, status, departure window,
    has_risk (any live journey with a HIGH+ latest assessment).
    Station-scoped principals only ever see flights touching their
    stations."""
    q = sa.select(Flight)
    if station:
        q = q.where(
            sa.or_(
                Flight.origin_station_id == station,
                Flight.destination_station_id == station,
            )
        )
    if scopes := _scope_ids(principal):
        q = q.where(
            sa.or_(
                Flight.origin_station_id.in_(scopes),
                Flight.destination_station_id.in_(scopes),
            )
        )
    if status:
        q = q.where(Flight.flight_status == status)
    if window_hours:
        now = get_clock().now()
        q = q.where(
            Flight.scheduled_departure_at.between(
                now - timedelta(hours=window_hours),
                now + timedelta(hours=window_hours),
            )
        )
    lim = pagination.clamp_limit(limit)
    q = pagination.apply_cursor(
        q, Flight.scheduled_departure_at, Flight.id, cursor
    )
    rows = (await session.execute(q.limit(lim + 1))).scalars().all()

    risky_flights = (
        await _risky_flight_ids(session, [f.id for f in rows[:lim]])
        if has_risk else set()
    )
    items = [
        _view(f) | ({"has_risk": f.id in risky_flights} if has_risk else {})
        for f in rows[:lim]
    ]
    if has_risk:
        items = [i for i in items if i["has_risk"]]
    out = {"items": items}
    if len(rows) > lim:
        last = rows[lim - 1]
        out["next_cursor"] = pagination.encode_cursor(
            last.scheduled_departure_at, last.id
        )
    return out


async def _risky_flight_ids(
    session: AsyncSession, flight_ids: list[uuid.UUID]
) -> set[uuid.UUID]:
    """Flights with ≥1 live journey whose latest assessment is HIGH+."""
    if not flight_ids:
        return set()
    latest = (
        sa.select(
            ConnectionAssessment.bag_journey_id,
            sa.func.max(ConnectionAssessment.assessed_at).label("mx"),
        )
        .group_by(ConnectionAssessment.bag_journey_id)
        .subquery()
    )
    rows = (
        await session.execute(
            sa.select(BagJourney.outbound_flight_id)
            .join(
                ConnectionAssessment,
                ConnectionAssessment.bag_journey_id == BagJourney.id,
            )
            .join(
                latest,
                sa.and_(
                    ConnectionAssessment.bag_journey_id == latest.c.bag_journey_id,
                    ConnectionAssessment.assessed_at == latest.c.mx,
                ),
            )
            .where(
                BagJourney.outbound_flight_id.in_(flight_ids),
                BagJourney.journey_status.notin_(
                    [JourneyStatus.RECOVERED, JourneyStatus.MISSED]
                ),
                ConnectionAssessment.risk_category.in_(HIGH_PLUS),
            )
        )
    ).scalars().all()
    return {r for r in rows if r}


@router.get("/{flight_id}")
async def get_flight(
    flight_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    principal: Principal = OpsView,
) -> dict:
    flight = await session.get(Flight, flight_id)
    if flight is None:
        raise not_found("FLIGHT_NOT_FOUND", f"flight {flight_id}")
    _flight_guard(principal, flight)
    return _view(flight)


@router.get("/{flight_id}/transfer-summary")
async def transfer_summary(
    flight_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    principal: Principal = OpsView,
) -> dict:
    """Transfer summary (09 §4): expected bags, confirmed, awaiting,
    at-risk, open cases, source freshness."""
    flight = await session.get(Flight, flight_id)
    if flight is None:
        raise not_found("FLIGHT_NOT_FOUND", f"flight {flight_id}")
    _flight_guard(principal, flight)

    journeys = (
        await session.execute(
            sa.select(BagJourney).where(BagJourney.outbound_flight_id == flight_id)
        )
    ).scalars().all()
    journey_ids = [j.id for j in journeys]

    confirmed = (
        await session.execute(
            sa.select(sa.func.count()).select_from(CanonicalEvent).where(
                CanonicalEvent.bag_journey_id.in_(journey_ids or [_nil()]),
                CanonicalEvent.event_type.in_([
                    EventType.BAG_LOADING_CONFIRMED,
                    EventType.BAG_RECOVERY_CONFIRMED,
                ]),
            )
        )
    ).scalar_one() if journey_ids else 0

    open_cases = (
        await session.execute(
            sa.select(sa.func.count()).select_from(RecoveryCase).where(
                RecoveryCase.bag_journey_id.in_(journey_ids or [_nil()]),
                RecoveryCase.status.notin_(list(TERMINAL_CASE_STATUSES)),
            )
        )
    ).scalar_one() if journey_ids else 0

    # latest-assessment risk distribution across this flight's journeys
    latest = (
        sa.select(
            ConnectionAssessment.bag_journey_id,
            sa.func.max(ConnectionAssessment.assessed_at).label("mx"),
        )
        .where(ConnectionAssessment.bag_journey_id.in_(journey_ids or [_nil()]))
        .group_by(ConnectionAssessment.bag_journey_id)
        .subquery()
    )
    risk_rows = (
        await session.execute(
            sa.select(
                ConnectionAssessment.risk_category, sa.func.count()
            )
            .join(
                latest,
                sa.and_(
                    ConnectionAssessment.bag_journey_id == latest.c.bag_journey_id,
                    ConnectionAssessment.assessed_at == latest.c.mx,
                ),
            )
            .group_by(ConnectionAssessment.risk_category)
        )
    ).all() if journey_ids else []
    risk_breakdown = {r[0].value: r[1] for r in risk_rows}

    # source freshness for the transfer station
    sources = (
        await session.execute(
            sa.select(SourceSystem).where(SourceSystem.status == "ACTIVE")
        )
    ).scalars().all()
    now = get_clock().now()
    freshness = []
    for src in sources:
        last = (
            await session.execute(
                sa.select(sa.func.max(RawEvent.received_at))
                .where(RawEvent.source_system_id == src.id)
            )
        ).scalar_one()
        age_s = (now - last).total_seconds() if last else None
        freshness.append({
            "source": src.name,
            "last_event_at": last,
            "age_seconds": age_s,
            "health": (
                SourceHealth.STALE.value
                if age_s is None or age_s > 900
                else SourceHealth.HEALTHY.value
            ),
        })

    status_counts: dict[str, int] = {}
    for j in journeys:
        status_counts[j.journey_status.value] = (
            status_counts.get(j.journey_status.value, 0) + 1
        )

    return {
        "flight_id": str(flight.id),
        "flight_number": flight.flight_number,
        "flight_status": flight.flight_status.value,
        "baggage_cutoff_at": flight.baggage_cutoff_at,
        "expected_bags": len(journeys),
        "confirmed_loaded": confirmed,
        "awaiting": max(0, len(journeys) - confirmed),
        "at_risk": risk_breakdown.get(RiskCategory.HIGH.value, 0)
        + risk_breakdown.get(RiskCategory.CRITICAL.value, 0),
        "journey_status_breakdown": status_counts,
        "risk_breakdown": risk_breakdown,
        "open_cases": open_cases,
        "source_freshness": freshness,
    }


@router.get("/{flight_id}/recovery-cases")
async def flight_cases(
    flight_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    principal: Principal = OpsView,
) -> dict:
    """Cases grouped by status for a flight's journeys (09 §4)."""
    flight = await session.get(Flight, flight_id)
    if flight is None:
        raise not_found("FLIGHT_NOT_FOUND", f"flight {flight_id}")
    _flight_guard(principal, flight)
    rows = (
        await session.execute(
            sa.select(RecoveryCase, BagJourney)
            .join(BagJourney, RecoveryCase.bag_journey_id == BagJourney.id)
            .where(BagJourney.outbound_flight_id == flight_id)
            .order_by(RecoveryCase.priority, RecoveryCase.opened_at)
        )
    ).all()
    grouped: dict[str, list] = {}
    for case, _journey in rows:
        grouped.setdefault(case.status.value, []).append({
            "id": str(case.id),
            "case_number": case.case_number,
            "bag_journey_id": str(case.bag_journey_id),
            "priority": case.priority.value,
            "opened_at": case.opened_at,
            "resolution_code": (
                case.resolution_code.value if case.resolution_code else None
            ),
        })
    return {
        "flight_id": str(flight_id),
        "total": len(rows),
        "groups": grouped,
    }


def _nil() -> uuid.UUID:
    return uuid.UUID(int=0)


def _view(f: Flight) -> dict:
    return {
        "id": str(f.id),
        "flight_number": f.flight_number,
        "operating_carrier": f.operating_carrier,
        "origin_station_id": str(f.origin_station_id),
        "destination_station_id": str(f.destination_station_id),
        "scheduled_departure_at": f.scheduled_departure_at,
        "estimated_departure_at": f.estimated_departure_at,
        "actual_departure_at": f.actual_departure_at,
        "scheduled_arrival_at": f.scheduled_arrival_at,
        "estimated_arrival_at": f.estimated_arrival_at,
        "actual_arrival_at": f.actual_arrival_at,
        "flight_status": f.flight_status,
        "baggage_cutoff_at": f.baggage_cutoff_at,
        "version": f.version,
    }
