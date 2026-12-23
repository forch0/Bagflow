import uuid as _uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from bagflow.contracts.enums import (
    AssessmentMethod,
    AssessmentTrigger,
    RiskCategory,
)
from bagflow.shared.db import Base
from bagflow.shared.orm import JsonB, created_at_col, ts, uuid_pk


class ConnectionAssessment(Base):
    """Immutable point-in-time evaluation (ADR-010: append-only)."""

    __tablename__ = "connection_assessments"
    __table_args__ = (
        sa.Index("ix_ca_journey_assessed", "bag_journey_id", "assessed_at"),
    )

    id: Mapped[_uuid.UUID] = uuid_pk()
    bag_journey_id: Mapped[_uuid.UUID] = mapped_column(
        sa.ForeignKey("bag_journeys.id"), nullable=False
    )
    risk_score: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    risk_category: Mapped[RiskCategory] = mapped_column(sa.Enum(RiskCategory), nullable=False)
    estimated_miss_probability: Mapped[float | None] = mapped_column(
        sa.Numeric(5, 4), nullable=True  # NULL until a calibrated model exists
    )
    data_confidence: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    contributing_factors: Mapped[list] = mapped_column(JsonB, nullable=False, default=list)
    assessment_method: Mapped[AssessmentMethod] = mapped_column(
        sa.Enum(AssessmentMethod), default=AssessmentMethod.RULES_V1
    )
    model_version: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
    review_deadline_at: Mapped[datetime | None] = ts(nullable=True)
    assessed_at: Mapped[datetime] = ts()
    trigger: Mapped[AssessmentTrigger] = mapped_column(
        sa.Enum(AssessmentTrigger), nullable=False
    )
    created_at = created_at_col()
