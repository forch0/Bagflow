"""RULES_V1 evaluator unit tests (doc 06 §3-8)."""

from datetime import UTC, datetime, timedelta

from bagflow.contracts.enums import (
    DataQuality,
    EventType,
    MilestoneStatus,
    RiskCategory,
)
from bagflow.modules.journey.milestones import Milestone
from bagflow.modules.risk.evaluator import (
    DEFAULT_BOUNDARIES,
    EvalInput,
    apply_hysteresis,
    evaluate,
)

NOW = datetime(2026, 12, 22, 19, 0, tzinfo=UTC)


def _ms(status: MilestoneStatus, etype: EventType = EventType.BAG_SORTED,
        due_at=None) -> Milestone:
    return Milestone(type=etype, status=status, due_at=due_at)


def _inp(**over) -> EvalInput:
    base = dict(
        now=NOW,
        journey_status="IN_PROGRESS",
        data_quality=DataQuality.GOOD,
        quality_flags=[],
        milestones=[_ms(MilestoneStatus.CONFIRMED)],
        has_confirmed_events=True,
        inbound_landed=True,
        inbound_delay_min=None,
        time_to_cutoff_min=None,
        source_healths={},
        has_active_case_task=False,
        median_transfer_min=None,
    )
    base.update(over)
    return EvalInput(**base)


def _weight(result, code):
    return next((f.weight for f in result.factors if f.code == code), 0)


def test_cutoff_pressure_tiers():
    assert _weight(evaluate(_inp(time_to_cutoff_min=10)), "CUTOFF_PRESSURE") == 40
    assert _weight(evaluate(_inp(time_to_cutoff_min=25)), "CUTOFF_PRESSURE") == 20
    assert _weight(evaluate(_inp(time_to_cutoff_min=40)), "CUTOFF_PRESSURE") == 10
    assert _weight(evaluate(_inp(time_to_cutoff_min=50)), "CUTOFF_PRESSURE") == 0
    assert _weight(evaluate(_inp()), "CUTOFF_PRESSURE") == 0


def test_missing_milestone_scaling_and_cap():
    one = evaluate(_inp(milestones=[_ms(MilestoneStatus.OVERDUE)]))
    assert _weight(one, "MISSING_TRANSFER_EVENT") == 25
    two = evaluate(_inp(milestones=[
        _ms(MilestoneStatus.OVERDUE, EventType.BAG_SORTED),
        _ms(MilestoneStatus.DUE, EventType.BAG_SENT_TO_LOADING),
    ]))
    assert _weight(two, "MISSING_TRANSFER_EVENT") == 35
    four = evaluate(_inp(milestones=[
        _ms(MilestoneStatus.OVERDUE, EventType.BAG_UNLOADED),
        _ms(MilestoneStatus.OVERDUE, EventType.BAG_TRANSFER_DELIVERED),
        _ms(MilestoneStatus.OVERDUE, EventType.BAG_TRANSFER_RECEIVED),
        _ms(MilestoneStatus.OVERDUE, EventType.BAG_SORTED),
    ]))
    assert _weight(four, "MISSING_TRANSFER_EVENT") == 40  # capped


def test_inbound_delay():
    assert _weight(evaluate(_inp(inbound_delay_min=20)), "INBOUND_DELAY") == 15
    assert _weight(evaluate(_inp(inbound_delay_min=10)), "INBOUND_DELAY") == 0


def test_incomplete_sequence():
    res = evaluate(_inp(milestones=[_ms(MilestoneStatus.OUT_OF_ORDER)]))
    assert _weight(res, "INCOMPLETE_SEQUENCE") == 15
    res = evaluate(_inp(milestones=[_ms(MilestoneStatus.CONTRADICTED)]))
    assert _weight(res, "INCOMPLETE_SEQUENCE") == 15


def test_no_confirmed_event_only_after_landing():
    res = evaluate(_inp(has_confirmed_events=False, inbound_landed=True,
                        milestones=[_ms(MilestoneStatus.PENDING)]))
    assert _weight(res, "NO_CONFIRMED_EVENT") == 20
    res = evaluate(_inp(has_confirmed_events=False, inbound_landed=False,
                        milestones=[_ms(MilestoneStatus.PENDING)]))
    assert _weight(res, "NO_CONFIRMED_EVENT") == 0


def test_stale_source():
    res = evaluate(_inp(source_healths={"synthetic_bhs": "STALE"}))
    assert _weight(res, "STALE_SOURCE") == 10
    res = evaluate(_inp(source_healths={"synthetic_bhs": "HEALTHY"}))
    assert _weight(res, "STALE_SOURCE") == 0


def test_feasibility_margin():
    res = evaluate(_inp(time_to_cutoff_min=25, median_transfer_min=45))
    assert _weight(res, "FEASIBILITY_MARGIN") == 20
    res = evaluate(_inp(time_to_cutoff_min=60, median_transfer_min=45))
    assert _weight(res, "FEASIBILITY_MARGIN") == 0


def test_recovery_in_progress_mitigates():
    res = evaluate(_inp(time_to_cutoff_min=10, has_active_case_task=True))
    assert _weight(res, "RECOVERY_IN_PROGRESS") == -15
    assert res.score == 25  # 40 - 15
    assert res.category == RiskCategory.ELEVATED


def test_categories_and_cap():
    assert evaluate(_inp()).category == RiskCategory.LOW
    assert evaluate(_inp(time_to_cutoff_min=10)).category == RiskCategory.ELEVATED
    big = _inp(
        time_to_cutoff_min=10,
        milestones=[_ms(MilestoneStatus.OVERDUE)],
        inbound_delay_min=30,
        has_confirmed_events=False,
    )
    res = evaluate(big)
    assert res.score <= 100
    assert res.category == RiskCategory.CRITICAL


def test_confidence_levels():
    assert evaluate(_inp()).data_confidence == "HIGH"
    assert evaluate(_inp(
        data_quality=DataQuality.DEGRADED)).data_confidence == "MEDIUM"
    assert evaluate(_inp(
        quality_flags=["LATE_ARRIVAL"])).data_confidence == "MEDIUM"
    assert evaluate(_inp(
        source_healths={"x": "DEGRADED"})).data_confidence == "MEDIUM"
    assert evaluate(_inp(
        data_quality=DataQuality.POOR)).data_confidence == "LOW"
    assert evaluate(_inp(
        quality_flags=["CONTRADICTORY_EVENTS"])).data_confidence == "LOW"
    assert evaluate(_inp(
        source_healths={"x": "STALE"})).data_confidence == "LOW"


def test_review_deadline():
    res = evaluate(_inp(time_to_cutoff_min=60))
    cutoff = NOW + timedelta(minutes=60)
    assert res.review_deadline_at == min(
        cutoff - timedelta(minutes=10), NOW + timedelta(minutes=15)
    )
    res = evaluate(_inp())
    assert res.review_deadline_at == NOW + timedelta(minutes=15)


def test_recoverable_flag():
    assert evaluate(_inp(time_to_cutoff_min=25)).recoverable is True
    assert evaluate(_inp(time_to_cutoff_min=10)).recoverable is False
    assert evaluate(_inp()).recoverable is None


def test_hysteresis():
    b = dict(DEFAULT_BOUNDARIES)
    # escalate freely
    assert apply_hysteresis(
        RiskCategory.CRITICAL, 80, (RiskCategory.HIGH, 55), b
    ) == RiskCategory.CRITICAL
    # 47 is within 5 of the HIGH boundary (50) → stays HIGH
    assert apply_hysteresis(
        RiskCategory.ELEVATED, 47, (RiskCategory.HIGH, 55), b
    ) == RiskCategory.HIGH
    # 44 clears the hysteresis band → allowed to regress
    assert apply_hysteresis(
        RiskCategory.ELEVATED, 44, (RiskCategory.HIGH, 55), b
    ) == RiskCategory.ELEVATED
    # no previous → trust the category
    assert apply_hysteresis(
        RiskCategory.ELEVATED, 30, None, b
    ) == RiskCategory.ELEVATED
