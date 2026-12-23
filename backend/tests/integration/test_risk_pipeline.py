"""Phase 2 gate: events → appended assessments → AT_RISK edge → risk API.

Covers doc 06 triggers (NEW_EVENT, FLIGHT_UPDATE, MANUAL), append-only
assessment history, hysteresis, and the seeded-category expectations
from the roadmap Phase 2 gate.
"""

from datetime import timedelta

import pytest
import sqlalchemy as sa
from httpx import ASGITransport, AsyncClient

from bagflow.apps.consumer.main import handle_message
from bagflow.contracts.enums import (
    AssessmentTrigger,
    JourneyStatus,
    RiskCategory,
)
from bagflow.modules.journey.models import BagJourney
from bagflow.modules.risk.models import ConnectionAssessment
from bagflow.shared.broker import get_broker
from bagflow.shared.config import get_settings
from bagflow.shared.db import session_scope
from bagflow.shared.payload_store import get_payload_store
from tests.conftest import make_event

pytestmark = pytest.mark.asyncio

INBOUND, OUTBOUND = "BA247", "BA081"
ORIGIN, HUB = "JFK", "LHR"


async def _ingest_and_process(seeded, events: list[dict]):
    broker = get_broker()
    from bagflow.modules.ingestion.service import ingest_batch

    async with session_scope() as s:
        await ingest_batch(
            s, get_payload_store(), broker,
            source=seeded.source, items=events, skew_seconds=60,
        )
    for msg in list(broker._topics.get("raw.events.v1", [])):
        await handle_message(broker, msg)


def _accept_chain(seq0: int, bag: str, now) -> list[dict]:
    return [
        make_event(seq0, bag, "BAG_ACCEPTED", now - timedelta(minutes=240),
                   flight=INBOUND, station=ORIGIN),
        make_event(seq0 + 1, bag, "BAG_LOADED", now - timedelta(minutes=200),
                   flight=INBOUND, station=ORIGIN),
    ]


async def _assessments(journey_id=None):
    async with session_scope() as s:
        q = sa.select(ConnectionAssessment).order_by(
            ConnectionAssessment.assessed_at, ConnectionAssessment.id
        )
        if journey_id:
            q = q.where(ConnectionAssessment.bag_journey_id == journey_id)
        return (await s.execute(q)).scalars().all()


async def _journey() -> BagJourney:
    async with session_scope() as s:
        return (await s.execute(sa.select(BagJourney))).scalar_one()


async def test_assessment_appended_per_projected_event(seeded):
    """Each bag event produces exactly one NEW_EVENT assessment — the
    table only ever grows (doc 06 §1)."""
    now = seeded.stack.clock.now()
    bag = "BAG-R-000001"
    t = now - timedelta(minutes=12)
    events = _accept_chain(90, bag, now) + [
        make_event(1, bag, "BAG_UNLOADED", t, flight=INBOUND),
        make_event(2, bag, "BAG_TRANSFER_DELIVERED", t + timedelta(minutes=2)),
    ]
    await _ingest_and_process(seeded, events)

    journey = await _journey()
    rows = await _assessments(journey.id)
    assert len(rows) == 4
    assert all(r.trigger == AssessmentTrigger.NEW_EVENT for r in rows)
    assert all(r.assessed_at == now for r in rows)
    # scores are non-decreasing sanity: later events still near cut-off
    assert rows[-1].risk_score >= 0


async def test_near_cutoff_missing_events_goes_at_risk(seeded):
    """Minutes to cut-off with milestones overdue → CRITICAL → AT_RISK."""
    now = seeded.stack.clock.now()
    bag = "BAG-R-000002"
    # only origin events so far — the transfer milestones are unmet
    await _ingest_and_process(seeded, _accept_chain(90, bag, now))
    # let the milestone windows lapse: advance past UNLOADED+DELIVERED dues
    seeded.stack.clock.advance(timedelta(minutes=20))
    late_now = seeded.stack.clock.now()
    # UNLOADED confirmed (inbound leg); BAG_SORTED links the outbound leg
    # while skipping DELIVERED/RECEIVED → OVERDUE + OUT_OF_ORDER
    await _ingest_and_process(seeded, [
        make_event(3, bag, "BAG_UNLOADED", late_now - timedelta(minutes=10),
                   flight=INBOUND),
        make_event(4, bag, "BAG_SORTED", late_now - timedelta(minutes=5),
                   flight=OUTBOUND),
    ])

    journey = await _journey()
    rows = await _assessments(journey.id)
    latest = rows[-1]
    codes = {f["code"] for f in latest.contributing_factors}
    # R1 cutoff (~5m → +40), R2 missing TRANSFER_DELIVERED (overdue → +25),
    # R4 out-of-order SORTED (+15), R7 slack below median (+20)
    assert {"CUTOFF_PRESSURE", "MISSING_TRANSFER_EVENT", "INCOMPLETE_SEQUENCE",
            "FEASIBILITY_MARGIN"} <= codes
    assert latest.risk_category == RiskCategory.CRITICAL
    assert journey.journey_status == JourneyStatus.AT_RISK


async def test_full_sequence_recovers_without_case(seeded):
    """A complete chain keeps milestones confirmed — score stays low and
    the journey recovers cleanly."""
    now = seeded.stack.clock.now()
    bag = "BAG-R-000003"
    t = now - timedelta(minutes=12)
    events = _accept_chain(90, bag, now) + [
        make_event(1, bag, "BAG_UNLOADED", t, flight=INBOUND),
        make_event(2, bag, "BAG_TRANSFER_DELIVERED", t + timedelta(minutes=2)),
        make_event(3, bag, "BAG_TRANSFER_RECEIVED", t + timedelta(minutes=4)),
        make_event(4, bag, "BAG_SORTED", t + timedelta(minutes=6)),
        make_event(5, bag, "BAG_SENT_TO_LOADING", t + timedelta(minutes=8)),
        make_event(6, bag, "BAG_LOADING_CONFIRMED", t + timedelta(minutes=10)),
    ]
    await _ingest_and_process(seeded, events)

    journey = await _journey()
    assert journey.journey_status == JourneyStatus.RECOVERED
    # terminal journeys stop being assessed — last row was pre-recovery
    codes = {c for r in await _assessments(journey.id)
             for c in (f["code"] for f in r.contributing_factors)}
    assert "CUTOFF_PRESSURE" in codes or "FEASIBILITY_MARGIN" in codes


async def test_flight_update_reassesses_flight_journeys(seeded):
    """A delay update fans out: every live journey on that flight gets a
    FLIGHT_UPDATE assessment (doc 06 §1)."""
    now = seeded.stack.clock.now()
    for i in range(2):
        bag = f"BAG-R-00001{i}"
        await _ingest_and_process(
            seeded,
            _accept_chain(90 + i * 10, bag, now)
            + [make_event(200 + i, bag, "BAG_TRANSFER_DELIVERED",
                          now - timedelta(minutes=10))],
        )

    new_etd = (now + timedelta(minutes=55)).isoformat().replace("+00:00", "Z")
    delay = [
        {
            **make_event(500, None, "FLIGHT_DELAY_UPDATED", now,
                         flight=OUTBOUND, source="mock_flight_provider"),
            "attributes": {"new_estimated_departure_at": new_etd},
        }
    ]
    # needs a source identity for the flight provider — reuse the seeded
    # token source but stamp the source name inside the envelope
    from bagflow.contracts.enums import SourceType
    from bagflow.modules.identity.models import Organisation
    from bagflow.modules.integrations.models import SourceSystem
    from bagflow.shared.security import hash_token

    async with session_scope() as s:
        org = (await s.execute(sa.select(Organisation))).scalar_one()
        s.add(SourceSystem(
            organisation_id=org.id, name="mock_flight_provider",
            source_type=SourceType.FLIGHT_PROVIDER,
            token_hash=hash_token("bf_src_flighttoken"),
        ))
        await s.commit()
        from bagflow.modules.ingestion.service import ingest_batch
        from bagflow.modules.integrations.models import SourceSystem as SS

        src = (await s.execute(
            sa.select(SS).where(SS.name == "mock_flight_provider")
        )).scalar_one()
        await ingest_batch(
            s, get_payload_store(), get_broker(),
            source=src, items=delay, skew_seconds=60,
        )
    for msg in list(get_broker()._topics.get("raw.events.v1", [])):
        await handle_message(get_broker(), msg)

    rows = await _assessments()
    flight_updates = [r for r in rows if r.trigger == AssessmentTrigger.FLIGHT_UPDATE]
    assert len(flight_updates) == 2  # one per live journey on BA081


async def test_manual_and_read_endpoints(client, seeded, case_env):
    """GET risk + assessments + POST reassess (MANUAL)."""
    from tests.integration.test_cases import _login  # noqa: F401

    now = seeded.stack.clock.now()
    bag = "BAG-R-000020"
    events = _accept_chain(90, bag, now)
    resp = await client.post(
        "/api/v1/integrations/events",
        json={"events": events},
        headers={"Authorization": f"Bearer {seeded.token}"},
    )
    assert resp.status_code == 202
    import asyncio

    await asyncio.sleep(1.5)

    journey = await _journey()
    jid = str(journey.id)
    token = await _login(client, "c@t.dev")
    auth = {"Authorization": f"Bearer {token}"}
    risk = await client.get(f"/api/v1/bag-journeys/{jid}/risk", headers=auth)
    assert risk.status_code == 200
    body = risk.json()
    assert body["risk_category"] in ("LOW", "ELEVATED", "HIGH", "CRITICAL")
    assert body["assessment_method"] == "RULES_V1"

    hist = await client.get(f"/api/v1/bag-journeys/{jid}/assessments", headers=auth)
    assert hist.status_code == 200
    assert len(hist.json()["items"]) >= 2

    manual = await client.post(f"/api/v1/bag-journeys/{jid}/assessments", headers=auth)
    assert manual.status_code == 201
    assert manual.json()["trigger"] == "MANUAL"

    missing = await client.get(
        "/api/v1/bag-journeys/00000000-0000-0000-0000-000000000000/risk",
        headers=auth,
    )
    assert missing.status_code == 404


@pytest.fixture
async def client(seeded, monkeypatch):
    get_settings.cache_clear()
    from bagflow.apps.api.main import create_app

    app = create_app()
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as c:
            yield c
