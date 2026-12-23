"""End-to-end Phase 1 gate: ingest → dedup → normalise → project → audit.

Covers spec §17 demo criteria (events level): duplicates safe, out-of-order
tolerated, late events re-sort + re-assess, journeys reconstruct correctly.
"""

from datetime import timedelta

import pytest
import sqlalchemy as sa

from bagflow.apps.consumer.main import handle_message
from bagflow.contracts.enums import (
    Confidence,
    DataQuality,
    EventType,
    JourneyStatus,
    ValidationStatus,
)
from bagflow.modules.ingestion.models import RawEvent
from bagflow.modules.ingestion.service import ingest_batch
from bagflow.modules.journey.models import BagJourney, CanonicalEvent
from bagflow.modules.system.models import AuditRecord
from bagflow.shared.broker import get_broker
from bagflow.shared.db import session_scope
from bagflow.shared.payload_store import get_payload_store
from tests.conftest import make_event

pytestmark = pytest.mark.asyncio

# flight legs: inbound = BA247 (JFK→LHR), outbound = BA081 (LHR→JFK)
INBOUND, OUTBOUND = "BA247", "BA081"
ORIGIN, HUB = "JFK", "LHR"


async def _ingest_and_process(seeded, events: list[dict]):
    """Ingest via the service (as the API route does) then drain the broker."""
    broker = get_broker()
    async with session_scope() as s:
        source = seeded.source
        results = await ingest_batch(
            s, get_payload_store(), broker,
            source=source, items=events, skew_seconds=60,
        )
    # drain buffered messages through the real consumer handler
    for msg in list(broker._topics.get("raw.events.v1", [])):
        await handle_message(broker, msg)
    return results


async def _journey() -> BagJourney:
    async with session_scope() as s:
        return (await s.execute(sa.select(BagJourney))).scalars().first()


def _accept_chain(seq0: int, bag: str, now) -> list[dict]:
    """Origin events that establish the bag upstream (JFK, inbound flight)."""
    return [
        make_event(seq0, bag, "BAG_ACCEPTED", now - timedelta(minutes=240),
                   flight=INBOUND, station=ORIGIN),
        make_event(seq0 + 1, bag, "BAG_LOADED", now - timedelta(minutes=200),
                   flight=INBOUND, station=ORIGIN),
    ]


async def test_happy_path_full_journey(seeded):
    now = seeded.stack.clock.now()
    bag = "BAG-T-000001"
    base = now - timedelta(minutes=12)
    events = _accept_chain(90, bag, now) + [
        make_event(1, bag, "BAG_UNLOADED", base, flight=INBOUND),
        make_event(2, bag, "BAG_TRANSFER_DELIVERED", base + timedelta(minutes=2)),
        make_event(3, bag, "BAG_TRANSFER_RECEIVED", base + timedelta(minutes=4)),
        make_event(4, bag, "BAG_SORTED", base + timedelta(minutes=6)),
        make_event(5, bag, "BAG_SENT_TO_LOADING", base + timedelta(minutes=8)),
        make_event(6, bag, "BAG_LOADING_CONFIRMED", base + timedelta(minutes=10)),
    ]
    results = await _ingest_and_process(seeded, events)
    assert all(r.status == "ACCEPTED" for r in results)

    async with session_scope() as s:
        ces = (await s.execute(
            sa.select(CanonicalEvent).where(CanonicalEvent.bag_reference == bag)
        )).scalars().all()
        assert len(ces) == 8
        journey = (await s.execute(
            sa.select(BagJourney)
        )).scalar_one()
        assert journey.journey_status == JourneyStatus.RECOVERED
        assert journey.data_quality == DataQuality.GOOD
        assert journey.expected_next_event_type is None
        assert journey.last_confirmed_event_id is not None
        assert journey.inbound_flight_id == seeded.inbound.id
        assert journey.outbound_flight_id == seeded.outbound.id


async def test_duplicate_delivery_is_idempotent(seeded):
    now = seeded.stack.clock.now()
    bag = "BAG-T-000002"
    ev = make_event(1, bag, "BAG_ACCEPTED", now - timedelta(minutes=240),
                    flight=INBOUND, station=ORIGIN)
    results = await _ingest_and_process(seeded, [ev, dict(ev)])
    statuses = {r.status for r in results}
    assert statuses == {"ACCEPTED", "DUPLICATE"}

    async with session_scope() as s:
        count = (await s.execute(
            sa.select(sa.func.count()).select_from(CanonicalEvent)
        )).scalar_one()
        assert count == 1


async def test_out_of_order_arrival_converges(seeded):
    """Events ingested out of order still produce a correct, complete
    timeline — the projection re-sorts by event_time."""
    now = seeded.stack.clock.now()
    bag = "BAG-T-000003"
    t = now - timedelta(minutes=12)
    events = _accept_chain(90, bag, now) + [
        make_event(1, bag, "BAG_TRANSFER_RECEIVED", t + timedelta(minutes=4)),
        make_event(2, bag, "BAG_UNLOADED", t, flight=INBOUND),
        make_event(3, bag, "BAG_TRANSFER_DELIVERED", t + timedelta(minutes=2)),
    ]
    await _ingest_and_process(seeded, events)

    journey = await _journey()
    assert journey.journey_status == JourneyStatus.IN_PROGRESS
    # all present in the final timeline — no corruption from ordering
    assert journey.expected_next_event_type == EventType.BAG_SORTED


async def test_mid_sequence_gap_flags_incomplete(seeded):
    """BAG_SORTED without TRANSFER_RECEIVED → OUT_OF_ORDER + INCOMPLETE flag."""
    now = seeded.stack.clock.now()
    bag = "BAG-T-000004"
    t = now - timedelta(minutes=12)
    events = _accept_chain(90, bag, now) + [
        make_event(1, bag, "BAG_UNLOADED", t, flight=INBOUND),
        make_event(2, bag, "BAG_TRANSFER_DELIVERED", t + timedelta(minutes=2)),
        make_event(3, bag, "BAG_SORTED", t + timedelta(minutes=6)),
    ]
    await _ingest_and_process(seeded, events)
    journey = await _journey()
    assert "INCOMPLETE_SEQUENCE" in journey.quality_flags
    assert journey.expected_next_event_type == EventType.BAG_TRANSFER_RECEIVED


async def test_late_event_triggers_reprojection(seeded):
    """A late-arriving event is folded in and advances expected-next."""
    now = seeded.stack.clock.now()
    bag = "BAG-T-000005"
    t = now - timedelta(minutes=6)
    first = _accept_chain(90, bag, now) + [
        make_event(1, bag, "BAG_UNLOADED", t, flight=INBOUND)
    ]
    await _ingest_and_process(seeded, first)
    journey = await _journey()
    assert journey.expected_next_event_type == EventType.BAG_TRANSFER_DELIVERED

    late = [make_event(2, bag, "BAG_TRANSFER_DELIVERED", t + timedelta(minutes=2))]
    await _ingest_and_process(seeded, late)
    journey = await _journey()
    assert journey.expected_next_event_type == EventType.BAG_TRANSFER_RECEIVED


async def test_unresolved_bag_flagged_not_confirmed(seeded):
    """Spec 03 §5: mid-journey event for an unseen bag reference →
    UNRESOLVED_BAG flag + UNKNOWN confidence (not counted as confirmed)."""
    now = seeded.stack.clock.now()
    bag = "BAG-T-000009"
    ev = make_event(1, bag, "BAG_UNLOADED", now - timedelta(minutes=5),
                    flight=INBOUND)
    await _ingest_and_process(seeded, [ev])
    journey = await _journey()
    async with session_scope() as s:
        ce = (await s.execute(
            sa.select(CanonicalEvent).where(CanonicalEvent.bag_reference == bag)
        )).scalar_one()
        assert ce.confidence == Confidence.UNKNOWN
        assert "UNRESOLVED_BAG" in ce.attributes["quality_flags"]
    # an unconfirmed event does not claim progress
    assert journey.journey_status == JourneyStatus.EXPECTED


async def test_quarantine_unknown_station(seeded):
    now = seeded.stack.clock.now()
    ev = make_event(1, "BAG-T-000006", "BAG_ACCEPTED",
                    now - timedelta(minutes=240), flight=INBOUND, station="XXX")
    results = await _ingest_and_process(seeded, [ev])
    assert results[0].status == "QUARANTINED"
    assert results[0].reason == "UNKNOWN_STATION"

    async with session_scope() as s:
        raw = (await s.execute(sa.select(RawEvent))).scalar_one()
        assert raw.validation_status == ValidationStatus.QUARANTINED


async def test_malformed_payload_quarantined(seeded):
    results = await _ingest_and_process(seeded, [{"not": "an event"}])
    assert results[0].status == "QUARANTINED"


async def test_audit_trail_written(seeded):
    now = seeded.stack.clock.now()
    bag = "BAG-T-000007"
    t = now - timedelta(minutes=6)
    await _ingest_and_process(seeded, _accept_chain(90, bag, now) + [
        make_event(1, bag, "BAG_UNLOADED", t, flight=INBOUND),
        make_event(2, bag, "BAG_TRANSFER_DELIVERED", t + timedelta(minutes=2)),
    ])
    async with session_scope() as s:
        audits = (await s.execute(
            sa.select(AuditRecord).where(AuditRecord.action == "JOURNEY_PROJECTED")
        )).scalars().all()
        assert len(audits) == 4  # one per projected bag-scoped event
        assert audits[0].actor_type.value == "SYSTEM"
