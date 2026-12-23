"""Milestone projection (doc 05 §3): due times, statuses, expected-next."""

from datetime import UTC, datetime, timedelta

from bagflow.contracts.enums import EventType, MilestoneStatus
from bagflow.modules.journey.milestones import (
    DEFAULT_MILESTONES,
    ObservedEvent,
    compute_due_times,
    project_timeline,
)

ARRIVAL = datetime(2026, 12, 22, 18, 30, tzinfo=UTC)
CUTOFF = datetime(2026, 12, 22, 19, 15, tzinfo=UTC)
NOW = datetime(2026, 12, 22, 18, 55, tzinfo=UTC)


def obs(i, etype, t):
    return ObservedEvent(id=f"e{i}", event_type=etype, event_time=t,
                         confidence="SOURCE_CONFIRMED")


def test_due_times_anchor_to_arrival_and_cutoff():
    dues = compute_due_times(
        DEFAULT_MILESTONES, inbound_arrival=ARRIVAL, cutoff=CUTOFF
    )
    assert dues[EventType.BAG_UNLOADED] == ARRIVAL + timedelta(minutes=20)
    assert dues[EventType.BAG_TRANSFER_DELIVERED] == ARRIVAL + timedelta(minutes=35)
    assert dues[EventType.BAG_LOADING_CONFIRMED] == CUTOFF


def test_missing_anchors_give_none():
    dues = compute_due_times(DEFAULT_MILESTONES, inbound_arrival=None, cutoff=None)
    assert all(v is None for v in dues.values())


def test_full_chain_all_confirmed():
    t = ARRIVAL + timedelta(minutes=5)
    events = [
        obs(1, EventType.BAG_UNLOADED, t),
        obs(2, EventType.BAG_TRANSFER_DELIVERED, t + timedelta(minutes=10)),
        obs(3, EventType.BAG_TRANSFER_RECEIVED, t + timedelta(minutes=20)),
        obs(4, EventType.BAG_SORTED, t + timedelta(minutes=30)),
        obs(5, EventType.BAG_SENT_TO_LOADING, t + timedelta(minutes=40)),
        obs(6, EventType.BAG_LOADING_CONFIRMED, t + timedelta(minutes=50)),
    ]
    tl = project_timeline(
        DEFAULT_MILESTONES, events, inbound_arrival=ARRIVAL, cutoff=CUTOFF, now=NOW
    )
    assert all(m.status == MilestoneStatus.CONFIRMED for m in tl.milestones)
    assert tl.expected_next is None
    assert tl.last_confirmed_event_id == "e6"


def test_gap_marks_later_events_out_of_order():
    # NOW past RECEIVED's due (19:15) so the gap is OVERDUE
    late_now = ARRIVAL + timedelta(minutes=50)
    t = ARRIVAL + timedelta(minutes=5)
    events = [
        obs(1, EventType.BAG_UNLOADED, t),
        obs(2, EventType.BAG_TRANSFER_DELIVERED, t + timedelta(minutes=10)),
        # TRANSFER_RECEIVED missing
        obs(4, EventType.BAG_SORTED, t + timedelta(minutes=30)),
        obs(5, EventType.BAG_SENT_TO_LOADING, t + timedelta(minutes=40)),
    ]
    tl = project_timeline(
        DEFAULT_MILESTONES, events, inbound_arrival=ARRIVAL, cutoff=CUTOFF, now=late_now
    )
    by_type = {m.type: m for m in tl.milestones}
    assert by_type[EventType.BAG_TRANSFER_RECEIVED].status == MilestoneStatus.OVERDUE
    assert by_type[EventType.BAG_SORTED].status == MilestoneStatus.OUT_OF_ORDER
    assert tl.expected_next == EventType.BAG_TRANSFER_RECEIVED


def test_overdue_and_due_and_pending():
    # now just past first milestone due
    now = ARRIVAL + timedelta(minutes=22)
    events = [obs(1, EventType.BAG_UNLOADED, ARRIVAL + timedelta(minutes=6))]
    tl = project_timeline(
        DEFAULT_MILESTONES, events, inbound_arrival=ARRIVAL, cutoff=CUTOFF, now=now
    )
    by_type = {m.type: m for m in tl.milestones}
    assert by_type[EventType.BAG_UNLOADED].status == MilestoneStatus.CONFIRMED
    assert by_type[EventType.BAG_TRANSFER_DELIVERED].status == MilestoneStatus.DUE


def test_time_inversion_marks_contradicted():
    t = ARRIVAL + timedelta(minutes=5)
    events = [
        obs(1, EventType.BAG_UNLOADED, t),
        obs(2, EventType.BAG_TRANSFER_DELIVERED, t + timedelta(minutes=10)),
        obs(3, EventType.BAG_TRANSFER_RECEIVED, t + timedelta(minutes=12)),
        obs(4, EventType.BAG_SORTED, ARRIVAL + timedelta(minutes=3)),  # before unload!
    ]
    tl = project_timeline(
        DEFAULT_MILESTONES, events, inbound_arrival=ARRIVAL, cutoff=CUTOFF, now=NOW
    )
    by_type = {m.type: m for m in tl.milestones}
    assert by_type[EventType.BAG_SORTED].status == MilestoneStatus.CONTRADICTED


def test_superseded_events_excluded():
    t = ARRIVAL + timedelta(minutes=5)
    e1 = obs(1, EventType.BAG_UNLOADED, t)
    e1.superseded = True
    events = [e1]
    tl = project_timeline(
        DEFAULT_MILESTONES, events, inbound_arrival=ARRIVAL, cutoff=CUTOFF, now=NOW
    )
    assert tl.milestones[0].status != MilestoneStatus.CONFIRMED
    assert tl.last_confirmed_event_id is None
