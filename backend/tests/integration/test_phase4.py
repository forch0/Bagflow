"""Phase 4 gate: ops-surface APIs — flight aggregates, quarantine ops,
manual events, analytics, pagination."""

import asyncio
from datetime import timedelta

import pytest
import sqlalchemy as sa

from bagflow.modules.ingestion.models import RawEvent
from bagflow.modules.journey.models import Bag, CanonicalEvent
from bagflow.shared.db import session_scope
from tests.conftest import make_event
from tests.integration.test_cases import (  # case_env + client via conftest
    _login,
    _open_case_via_risk,
)

pytestmark = pytest.mark.asyncio


async def _wait_for(predicate, tries=40):
    for _ in range(tries):
        if await predicate():
            return True
        await asyncio.sleep(0.5)
    return False


async def test_flight_summary_and_case_grouping(client, case_env):
    """Transfer summary + grouped case list for the outbound flight."""
    case = await _open_case_via_risk(case_env, "BAG-P-000001", client=client)
    assert case is not None
    token = await _login(client, "c@t.dev")
    auth = {"Authorization": f"Bearer {token}"}
    fid = str(case_env.outbound.id)

    r = await client.get("/api/v1/flights?has_risk=true", headers=auth)
    assert r.status_code == 200

    r = await client.get(f"/api/v1/flights/{fid}/transfer-summary", headers=auth)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["expected_bags"] >= 1
    assert d["open_cases"] >= 1
    assert d["source_freshness"], "coverage metadata required"
    assert d["at_risk"] >= 1

    r = await client.get(f"/api/v1/flights/{fid}/recovery-cases", headers=auth)
    assert r.status_code == 200
    assert r.json()["total"] >= 1
    groups = r.json()["groups"]
    assert any(str(case.id) in [i["id"] for i in v] for v in groups.values())


async def test_auth_me(client, case_env):
    token = await _login(client, "c@t.dev")
    r = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert r.status_code == 200
    d = r.json()
    assert d["email"] == "c@t.dev"
    assert d["roles"][0]["role"] == "CONTROLLER"
    assert "cases:create" in d["capabilities"]


async def test_manual_event_pipeline(client, case_env):
    """POST /events/manual → identical pipeline → canonical event."""
    token = await _login(client, "c@t.dev")
    auth = {"Authorization": f"Bearer {token}"}
    now = case_env.stack.clock.now()
    r = await client.post(
        "/api/v1/events/manual", headers=auth,
        json={
            "event_type": "BAG_SORTED",
            "bag_reference": "BAG-P-000099",
            "flight_reference": "BA081",
            "station": "LHR",
            "event_time": (now - timedelta(minutes=2)).isoformat().replace(
                "+00:00", "Z"
            ),
            "note": "visual sort confirmation",
        },
    )
    assert r.status_code == 202, r.text
    assert r.json()["status"] == "ACCEPTED"

    async def _canonical_exists():
        async with session_scope() as s:
            return (await s.execute(
                sa.select(sa.func.count()).select_from(CanonicalEvent).where(
                    CanonicalEvent.bag_reference == "BAG-P-000099"
                )
            )).scalar_one() >= 1

    assert await _wait_for(_canonical_exists)


async def test_quarantine_filter_and_reprocess(client, case_env):
    """Future event → quarantine → filter by reason → admin reprocess
    puts it back through the consumer (revalidation happens there)."""
    token = await _login(client, "ad@t.dev")
    auth = {"Authorization": f"Bearer {token}"}
    now = case_env.stack.clock.now()

    bad = make_event(
        900, "BAG-P-000200", "BAG_SORTED",
        now + timedelta(hours=2),  # beyond skew → FUTURE_EVENT_TIME
    )
    async with session_scope() as s:
        from bagflow.modules.ingestion.service import ingest_batch
        from bagflow.shared.broker import get_broker
        from bagflow.shared.payload_store import get_payload_store

        results = await ingest_batch(
            s, get_payload_store(), get_broker(),
            source=case_env.source, items=[bad], skew_seconds=60,
        )
    assert results[0].status == "QUARANTINED"

    r = await client.get(
        "/api/v1/integrations/quarantine?reason=FUTURE_EVENT_TIME",
        headers=auth,
    )
    assert r.status_code == 200
    items = r.json()["items"]
    assert items and items[0]["reason"] == "FUTURE_EVENT_TIME"
    raw_id = items[0]["id"]

    r = await client.post(
        f"/api/v1/integrations/quarantine/{raw_id}/reprocess", headers=auth
    )
    assert r.status_code == 202
    assert r.json()["status"] == "requeued"

    async def _processed():
        async with session_scope() as s:
            raw = await s.get(RawEvent, __import__("uuid").UUID(raw_id))
            return raw is not None and raw.processed_at is not None

    assert await _wait_for(_processed)


async def test_integrations_import(client, case_env):
    """POST /integrations/import: JSON file upload → same pipeline;
    re-import dedups via content-derived source_event_id."""
    import json as _json
    from datetime import UTC

    from bagflow.modules.journey.models import Bag
    from bagflow.shared.db import session_scope

    now = case_env.stack.clock.now()
    bag_tag = "BAG-IMP-000001"
    events = [
        {
            "event_type": "BAG_ACCEPTED",
            "bag_reference": bag_tag,
            "flight_reference": "BA247",
            "station": "JFK",
            "event_time": (now - timedelta(minutes=40)).astimezone(UTC)
            .isoformat().replace("+00:00", "Z"),
            "source_event_id": "imp-1",
        },
        {
            "event_type": "BAG_UNLOADED",
            "bag_reference": bag_tag,
            "flight_reference": "BA247",
            "station": "LHR",
            "event_time": (now - timedelta(minutes=10)).astimezone(UTC)
            .isoformat().replace("+00:00", "Z"),
            # no source_event_id → deterministic content id
        },
    ]
    files = {
        "file": (
            "catchup.json",
            _json.dumps({"events": events}),
            "application/json",
        )
    }
    auth = {"Authorization": f"Bearer {case_env.token}"}
    r = await client.post("/api/v1/integrations/import", files=files, headers=auth)
    assert r.status_code == 202, r.text
    d = r.json()
    assert d["accepted"] == 2 and d["rejected"] == 0

    # re-import the same file → both rows dedup
    r2 = await client.post("/api/v1/integrations/import", files=files, headers=auth)
    assert r2.json()["duplicates"] == 2

    # journey folds the imported events like any other
    async def _seen():
        async with session_scope() as s:
            b = (await s.execute(
                sa.select(Bag).where(Bag.bag_tag_reference == bag_tag)
            )).scalar_one_or_none()
            return b is not None

    assert await _wait_for(_seen)

    # CSV path
    csv_body = (
        "event_type,bag_reference,flight_reference,station,event_time,"
        "source_event_id,attr_handler\n"
        f'BAG_SORTED,{bag_tag},BA081,LHR,'
        f'{(now - timedelta(minutes=5)).astimezone(UTC).isoformat().replace("+00:00", "Z")}'
        ",imp-csv-1,Swissport\n"
    )
    r3 = await client.post(
        "/api/v1/integrations/import",
        files={"file": ("rows.csv", csv_body, "text/csv")},
        headers=auth,
    )
    assert r3.status_code == 202, r3.text
    assert r3.json()["accepted"] == 1


async def test_analytics_endpoints(client, case_env):
    """All four analytics endpoints return metrics + data_coverage."""
    await _open_case_via_risk(case_env, "BAG-P-000300", client=client)
    token = await _login(client, "c@t.dev")
    auth = {"Authorization": f"Bearer {token}"}

    for name in ("transfer-performance", "recovery-performance",
                 "event-quality", "risk-performance"):
        r = await client.get(f"/api/v1/analytics/{name}", headers=auth)
        assert r.status_code == 200, f"{name}: {r.text}"
        d = r.json()
        assert "metrics" in d and "data_coverage" in d, name
        assert "sources_included" in d["data_coverage"]

    # doc 12 §5: handoff latency — items carry station/stage/period stats
    r = await client.get("/api/v1/analytics/handoff-latency", headers=auth)
    assert r.status_code == 200
    d = r.json()
    assert "items" in d and "data_coverage" in d
    for item in d["items"]:
        assert item["samples"] >= 1 and item["median_min"] is not None
        assert "->" in item["stage"]

    tp = (await client.get(
        "/api/v1/analytics/transfer-performance", headers=auth
    )).json()
    assert tp["metrics"]["transfer_bags_total"] >= 1

    ep = (await client.get(
        "/api/v1/analytics/risk-performance", headers=auth
    )).json()
    assert ep["metrics"]["cases_opened"] >= 1


async def test_bag_events_pagination(client, case_env):
    """Cursor pagination: limit=1 → next_cursor → page 2 differs."""
    bag_tag = "BAG-P-000400"
    now = case_env.stack.clock.now()
    events = [
        make_event(910 + i, bag_tag, et,
                   now - timedelta(minutes=30 - i * 5),
                   flight="BA247", station="JFK" if i < 2 else "LHR")
        for i, et in enumerate(
            ["BAG_ACCEPTED", "BAG_LOADED", "BAG_UNLOADED"]
        )
    ]
    r = await client.post(
        "/api/v1/integrations/events", json={"events": events},
        headers={"Authorization": f"Bearer {case_env.token}"},
    )
    assert r.status_code == 202

    async def _bag_ready():
        async with session_scope() as s:
            b = (await s.execute(
                sa.select(Bag).where(Bag.bag_tag_reference == bag_tag)
            )).scalar_one_or_none()
            if b is None:
                return False
            n = (await s.execute(
                sa.select(sa.func.count()).select_from(CanonicalEvent).where(
                    CanonicalEvent.bag_id == b.id
                )
            )).scalar_one()
            return n >= 3
            # noqa

    assert await _wait_for(_bag_ready)

    async with session_scope() as s:
        bag = (await s.execute(
            sa.select(Bag).where(Bag.bag_tag_reference == bag_tag)
        )).scalar_one()
        bag_id = str(bag.id)

    token = await _login(client, "c@t.dev")
    auth = {"Authorization": f"Bearer {token}"}
    r = await client.get(
        f"/api/v1/bags/{bag_id}/events?limit=2", headers=auth
    )
    assert r.status_code == 200
    d = r.json()
    assert len(d["items"]) == 2
    assert "next_cursor" in d

    r2 = await client.get(
        f"/api/v1/bags/{bag_id}/events?limit=2&cursor={d['next_cursor']}",
        headers=auth,
    )
    assert r2.status_code == 200
    page2 = r2.json()["items"]
    assert len(page2) == 1
    assert page2[0]["id"] not in [i["id"] for i in d["items"]]
