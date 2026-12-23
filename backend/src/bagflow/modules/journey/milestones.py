"""Expected-vs-observed milestone computation (doc 05 §3-4).

Pure functions over (milestone template, anchor times, observed events, now)
so the whole thing is deterministic and unit-testable.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from bagflow.contracts.enums import EventType, MilestoneStatus

DEFAULT_MILESTONES: list[dict] = [
    {"type": "BAG_UNLOADED", "due_min_after_inbound_arrival": 20},
    {"type": "BAG_TRANSFER_DELIVERED", "due_min_after_prev": 15},
    {"type": "BAG_TRANSFER_RECEIVED", "due_min_after_prev": 10},
    {"type": "BAG_SORTED", "due_min_after_prev": 15},
    {"type": "BAG_SENT_TO_LOADING", "due_min_before_cutoff": 15},
    {"type": "BAG_LOADING_CONFIRMED", "due_min_before_cutoff": 0},
]


@dataclass
class ObservedEvent:
    """Minimal event view the projector feeds in (ordered by event_time)."""

    id: str
    event_type: EventType
    event_time: datetime
    confidence: str
    superseded: bool = False


@dataclass
class Milestone:
    type: EventType
    status: MilestoneStatus
    due_at: datetime | None = None
    event_id: str | None = None
    event_time: datetime | None = None
    minutes_overdue: float | None = None


@dataclass
class Timeline:
    milestones: list[Milestone] = field(default_factory=list)
    expected_next: EventType | None = None
    last_confirmed_event_id: str | None = None


def compute_due_times(
    template: list[dict],
    *,
    inbound_arrival: datetime | None,
    cutoff: datetime | None,
) -> dict[EventType, datetime | None]:
    """Resolve each milestone's due time from its anchor rule."""
    dues: dict[EventType, datetime | None] = {}
    prev_due: datetime | None = None
    for spec in template:
        mtype = EventType(spec["type"])
        due: datetime | None = None
        if "due_min_after_inbound_arrival" in spec:
            if inbound_arrival:
                due = inbound_arrival + timedelta(
                    minutes=spec["due_min_after_inbound_arrival"]
                )
        elif "due_min_after_prev" in spec:
            if prev_due:
                due = prev_due + timedelta(minutes=spec["due_min_after_prev"])
        elif "due_min_before_cutoff" in spec:
            if cutoff:
                due = cutoff - timedelta(minutes=spec["due_min_before_cutoff"])
        dues[mtype] = due
        if due is not None:
            prev_due = due
    return dues


def project_timeline(
    template: list[dict],
    events: list[ObservedEvent],
    *,
    inbound_arrival: datetime | None,
    cutoff: datetime | None,
    now: datetime,
) -> Timeline:
    dues = compute_due_times(
        template, inbound_arrival=inbound_arrival, cutoff=cutoff
    )

    live = [e for e in events if not e.superseded]
    first_by_type: dict[EventType, ObservedEvent] = {}
    for e in live:
        first_by_type.setdefault(e.event_type, e)

    milestones: list[Milestone] = []
    prev_due: datetime | None = None
    last_confirmed_time: datetime | None = None

    for spec in template:
        mtype = EventType(spec["type"])
        due = dues[mtype]
        event = first_by_type.get(mtype)
        ms = Milestone(type=mtype, status=MilestoneStatus.PENDING, due_at=due)

        if event is not None:
            ms.event_id = event.id
            ms.event_time = event.event_time
            earlier_missing = any(
                m.status in (MilestoneStatus.PENDING, MilestoneStatus.DUE, MilestoneStatus.OVERDUE)
                for m in milestones
            )
            if last_confirmed_time and event.event_time < last_confirmed_time:
                ms.status = MilestoneStatus.CONTRADICTED
            elif earlier_missing:
                ms.status = MilestoneStatus.OUT_OF_ORDER
            else:
                ms.status = MilestoneStatus.CONFIRMED
            if ms.status == MilestoneStatus.CONFIRMED:
                last_confirmed_time = event.event_time
        else:
            if due is None:
                ms.status = MilestoneStatus.PENDING
            elif now > due:
                ms.status = MilestoneStatus.OVERDUE
                ms.minutes_overdue = (now - due).total_seconds() / 60.0
            elif prev_due is not None and now > prev_due:
                ms.status = MilestoneStatus.DUE
            else:
                ms.status = MilestoneStatus.PENDING
        if due is not None:
            prev_due = due
        milestones.append(ms)

    expected_next = next(
        (m.type for m in milestones if m.status != MilestoneStatus.CONFIRMED), None
    )

    bag_events = [
        e
        for e in live
        if e.confidence == "SOURCE_CONFIRMED" and e.event_type in set(EventType)
    ]
    last_confirmed_id = (
        max(bag_events, key=lambda e: (e.event_time, e.id)).id if bag_events else None
    )

    return Timeline(
        milestones=milestones,
        expected_next=expected_next,
        last_confirmed_event_id=last_confirmed_id,
    )
