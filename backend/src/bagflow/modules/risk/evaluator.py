"""RULES_V1 evaluator (doc 06 §3-7).

Pure function: `evaluate(EvalInput) -> EvalResult` — same inputs always
produce the same assessment. Persistence, hysteresis and journey-state
edges are the caller's job (modules/risk/service.py).
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from bagflow.contracts.enums import (
    DataQuality,
    MilestoneStatus,
    QualityFlag,
    RiskCategory,
    SourceHealth,
)
from bagflow.modules.journey.milestones import Milestone

# default category lower bounds; overridden by station_cfg.risk_thresholds
DEFAULT_BOUNDARIES = {"ELEVATED": 25, "HIGH": 50, "CRITICAL": 75}
DEFAULT_MIN_INTERVENTION_MIN = 20.0
DEFAULT_HYSTERESIS = 5

# rule codes (stable strings — the API/UI render them verbatim)
R_CUTOFF = "CUTOFF_PRESSURE"
R_MISSING = "MISSING_TRANSFER_EVENT"
R_INBOUND_DELAY = "INBOUND_DELAY"
R_INCOMPLETE = "INCOMPLETE_SEQUENCE"
R_NO_CONFIRMED = "NO_CONFIRMED_EVENT"
R_STALE = "STALE_SOURCE"
R_FEASIBILITY = "FEASIBILITY_MARGIN"
R_RECOVERY = "RECOVERY_IN_PROGRESS"

DEFAULT_WEIGHTS: dict[str, Any] = {
    R_CUTOFF: {"lt15": 40, "lt30": 20, "lt45": 10},
    R_MISSING: {"base": 25, "per_extra": 10, "max": 40},
    R_INBOUND_DELAY: 15,
    R_INCOMPLETE: 15,
    R_NO_CONFIRMED: 20,
    R_STALE: 10,
    R_FEASIBILITY: 20,
    R_RECOVERY: -15,
}


@dataclass
class Factor:
    code: str
    weight: int
    detail: str
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"code": self.code, "weight": self.weight, "detail": self.detail}
        if self.evidence:
            d["evidence"] = self.evidence
        return d


@dataclass
class EvalInput:
    """Everything the rules need — assembled by the caller."""

    now: datetime
    journey_status: str
    data_quality: DataQuality
    quality_flags: list[str]
    milestones: list[Milestone]
    has_confirmed_events: bool
    inbound_landed: bool
    inbound_delay_min: float | None
    time_to_cutoff_min: float | None
    source_healths: dict[str, str]  # source name -> health value
    has_active_case_task: bool
    median_transfer_min: float | None
    weights: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    boundaries: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_BOUNDARIES))
    min_intervention_min: float = DEFAULT_MIN_INTERVENTION_MIN
    hysteresis: int = DEFAULT_HYSTERESIS


@dataclass
class EvalResult:
    score: int
    category: RiskCategory
    factors: list[Factor]
    data_confidence: str  # HIGH | MEDIUM | LOW — doc 06 §5
    review_deadline_at: datetime | None
    recoverable: bool | None  # None when no cutoff is known


def evaluate(inp: EvalInput) -> EvalResult:
    w = {**DEFAULT_WEIGHTS, **(inp.weights or {})}
    factors: list[Factor] = []

    # R1 — time pressure to the outbound baggage cut-off
    ttc = inp.time_to_cutoff_min
    if ttc is not None:
        cw = w[R_CUTOFF]
        if ttc < 15:
            weight = cw["lt15"]
        elif ttc < 30:
            weight = cw["lt30"]
        elif ttc < 45:
            weight = cw["lt45"]
        else:
            weight = 0
        if weight:
            factors.append(Factor(
                R_CUTOFF, weight,
                f"{ttc:.0f} minutes to loading cut-off",
            ))

    # R2 — milestones that are due/overdue with no event recorded
    missing = [
        m for m in inp.milestones
        if m.status in (MilestoneStatus.DUE, MilestoneStatus.OVERDUE)
    ]
    if missing:
        mw = w[R_MISSING]
        weight = min(mw["base"] + mw["per_extra"] * (len(missing) - 1), mw["max"])
        first = missing[0]
        due = f"{first.due_at:%H:%MZ}" if first.due_at else "unknown"
        factors.append(Factor(
            R_MISSING, weight,
            f"{first.type.value} expected by {due}, not recorded",
            evidence={"milestone": first.type.value, "count": len(missing)},
        ))

    # R3 — inbound leg ran late
    if inp.inbound_delay_min is not None and inp.inbound_delay_min > 15:
        factors.append(Factor(
            R_INBOUND_DELAY, w[R_INBOUND_DELAY],
            f"inbound arrived {inp.inbound_delay_min:.0f} minutes late",
        ))

    # R4 — sequence anomalies (out-of-order / contradicted milestones)
    anomalies = [
        m for m in inp.milestones
        if m.status in (MilestoneStatus.OUT_OF_ORDER, MilestoneStatus.CONTRADICTED)
    ]
    if anomalies:
        factors.append(Factor(
            R_INCOMPLETE, w[R_INCOMPLETE],
            f"{len(anomalies)} milestone(s) recorded out of sequence",
            evidence={"milestones": [m.type.value for m in anomalies]},
        ))

    # R5 — inbound landed but no confirmed bag event at all
    if inp.inbound_landed and not inp.has_confirmed_events:
        factors.append(Factor(
            R_NO_CONFIRMED, w[R_NO_CONFIRMED],
            "inbound landed; no confirmed bag events recorded",
        ))

    # R6 — a relevant feed is degraded (lowers confidence; not proof)
    unhealthy = {
        name: h for name, h in inp.source_healths.items()
        if h != SourceHealth.HEALTHY.value
    }
    if unhealthy:
        worst = min(unhealthy.values(), key=_health_rank)
        name = next(n for n, h in unhealthy.items() if h == worst)
        factors.append(Factor(
            R_STALE, w[R_STALE],
            f"source '{name}' is {worst.lower()} — evidence may be missing",
            evidence={"sources": unhealthy},
        ))

    # R7 — no slack left vs the station's typical transfer time
    if ttc is not None and inp.median_transfer_min is not None:
        slack = ttc - inp.median_transfer_min
        if slack < 0:
            factors.append(Factor(
                R_FEASIBILITY, w[R_FEASIBILITY],
                f"remaining slack {-slack:.0f} minutes below station median "
                f"transfer time ({inp.median_transfer_min:.0f}m)",
            ))

    # R8 — a recovery is already being worked (mitigating)
    if inp.has_active_case_task:
        factors.append(Factor(
            R_RECOVERY, w[R_RECOVERY],
            "recovery case open with an active task",
        ))

    score = max(0, min(100, sum(f.weight for f in factors)))
    category = _category(score, inp.boundaries)
    confidence = _confidence(inp, unhealthy)
    recoverable = (
        ttc > inp.min_intervention_min if ttc is not None else None
    )
    review_deadline = _review_deadline(inp)
    return EvalResult(
        score=score, category=category, factors=factors,
        data_confidence=confidence, review_deadline_at=review_deadline,
        recoverable=recoverable,
    )


def apply_hysteresis(
    category: RiskCategory, score: int, prev: tuple[RiskCategory, int] | None,
    boundaries: dict[str, int], hysteresis: int = DEFAULT_HYSTERESIS,
) -> RiskCategory:
    """Doc 06 §8: crossing DOWN a category requires the score to be at
    least `hysteresis` points below the boundary that raised it — stops
    flapping when a score hovers at a boundary."""
    if prev is None:
        return category
    prev_cat, _ = prev
    order = list(RiskCategory)
    if order.index(category) >= order.index(prev_cat):
        return category  # same or escalating — no hysteresis
    lower_bound = boundaries.get(prev_cat.value, 0)
    if score >= lower_bound - hysteresis:
        return prev_cat
    return category


def _category(score: int, boundaries: dict[str, int]) -> RiskCategory:
    b = {**DEFAULT_BOUNDARIES, **(boundaries or {})}
    if score >= b["CRITICAL"]:
        return RiskCategory.CRITICAL
    if score >= b["HIGH"]:
        return RiskCategory.HIGH
    if score >= b["ELEVATED"]:
        return RiskCategory.ELEVATED
    return RiskCategory.LOW


def _health_rank(health: str) -> int:
    order = {
        SourceHealth.HEALTHY.value: 0,
        SourceHealth.DEGRADED.value: 1,
        SourceHealth.STALE.value: 2,
        SourceHealth.DOWN.value: 3,
    }
    return order.get(health, 0)


def _confidence(inp: EvalInput, unhealthy: dict[str, str]) -> str:
    flags = set(inp.quality_flags or [])
    if (
        inp.data_quality == DataQuality.POOR
        or QualityFlag.CONTRADICTORY_EVENTS.value in flags
        or any(h in (SourceHealth.STALE.value, SourceHealth.DOWN.value)
               for h in unhealthy.values())
    ):
        return "LOW"
    if (
        inp.data_quality == DataQuality.DEGRADED
        or flags
        or unhealthy
    ):
        return "MEDIUM"
    return "HIGH"


def _review_deadline(inp: EvalInput) -> datetime | None:
    """min(cutoff − 10m, now + 15m) — doc 06 §6."""
    candidates = [inp.now + timedelta(minutes=15)]
    if inp.time_to_cutoff_min is not None:
        cutoff = inp.now + timedelta(minutes=inp.time_to_cutoff_min)
        candidates.append(cutoff - timedelta(minutes=10))
    return min(candidates)
