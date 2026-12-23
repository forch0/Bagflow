"""Risk read + manual-trigger endpoints (docs 06, 09 §5)."""

import uuid

import sqlalchemy as sa
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from bagflow.contracts.enums import AssessmentTrigger
from bagflow.modules.identity.auth import Principal, require
from bagflow.modules.journey.models import BagJourney
from bagflow.modules.risk.models import ConnectionAssessment
from bagflow.modules.risk.service import assess_journey
from bagflow.shared.db import get_session
from bagflow.shared.errors import not_found

router = APIRouter(prefix="/api/v1/bag-journeys", tags=["risk"])

OpsView = Depends(require("cases:view"))
ManualAssess = Depends(require("cases:create"))


def _scope_guard(principal: Principal, journey: BagJourney) -> None:
    if not principal.in_station(journey.transfer_station_id):
        raise not_found(
            "JOURNEY_NOT_FOUND", f"journey {journey.id} not found"
        )


@router.get("/{journey_id}/risk")
async def get_risk(
    journey_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    principal: Principal = OpsView,
) -> dict:
    """Latest assessment + factor list (09 §5)."""
    journey = await _require_journey(session, journey_id)
    _scope_guard(principal, journey)
    latest = (
        await session.execute(
            sa.select(ConnectionAssessment)
            .where(ConnectionAssessment.bag_journey_id == journey_id)
            .order_by(
                ConnectionAssessment.assessed_at.desc(),
                ConnectionAssessment.id.desc(),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if latest is None:
        raise not_found(
            "ASSESSMENT_NOT_FOUND", f"no assessment for journey {journey_id}"
        )
    return _view(latest)


@router.get("/{journey_id}/assessments")
async def list_assessments(
    journey_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    principal: Principal = OpsView,
    limit: int = 50,
) -> dict:
    """Append-only assessment history, newest first."""
    journey = await _require_journey(session, journey_id)
    _scope_guard(principal, journey)
    rows = (
        await session.execute(
            sa.select(ConnectionAssessment)
            .where(ConnectionAssessment.bag_journey_id == journey_id)
            .order_by(
                ConnectionAssessment.assessed_at.desc(),
                ConnectionAssessment.id.desc(),
            )
            .limit(min(limit, 200))
        )
    ).scalars().all()
    return {"items": [_view(r) for r in rows]}


@router.post("/{journey_id}/assessments", status_code=201)
async def reassess(
    journey_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    principal: Principal = ManualAssess,
) -> dict:
    """MANUAL trigger — a controller forces re-evaluation (doc 06 §1).
    Reassessment can open/reprioritise cases, so it carries the
    cases:create capability + station scope."""
    journey = await _require_journey(session, journey_id)
    _scope_guard(principal, journey)
    assessment = await assess_journey(session, journey, AssessmentTrigger.MANUAL)
    await session.commit()
    if assessment is None:
        from bagflow.shared.errors import conflict

        raise conflict(
            "JOURNEY_TERMINAL",
            f"journey {journey_id} is {journey.journey_status.value} — "
            "assessment no longer applies",
        )
    return _view(assessment)


async def _require_journey(
    session: AsyncSession, journey_id: uuid.UUID
) -> BagJourney:
    journey = await session.get(BagJourney, journey_id)
    if journey is None:
        raise not_found("JOURNEY_NOT_FOUND", f"journey {journey_id}")
    return journey


def _view(a: ConnectionAssessment) -> dict:
    return {
        "id": str(a.id),
        "bag_journey_id": str(a.bag_journey_id),
        "risk_score": a.risk_score,
        "risk_category": a.risk_category.value,
        "estimated_miss_probability": (
            float(a.estimated_miss_probability)
            if a.estimated_miss_probability is not None else None
        ),
        "data_confidence": a.data_confidence,
        "contributing_factors": a.contributing_factors,
        "assessment_method": a.assessment_method.value,
        "model_version": a.model_version,
        "review_deadline_at": a.review_deadline_at,
        "assessed_at": a.assessed_at,
        "trigger": a.trigger.value,
    }
