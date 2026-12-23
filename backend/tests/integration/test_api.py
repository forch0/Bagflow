"""HTTP-level tests: auth, batch ingest, problem envelope, health."""

import asyncio
from datetime import timedelta

import pytest
from httpx import ASGITransport, AsyncClient

from bagflow.shared.config import get_settings
from tests.conftest import make_event

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def client(seeded, monkeypatch):
    """ASGI app wired to the test stack (no real sockets)."""
    get_settings.cache_clear()
    from bagflow.apps.api.main import create_app

    # app lifespan re-inits globals — run it manually
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as c:
            yield c


async def test_ingest_requires_auth(client):
    resp = await client.post("/api/v1/integrations/events", json={"x": 1})
    assert resp.status_code == 401
    body = resp.json()
    assert body["error"]["code"] == "UNAUTHENTICATED"
    assert "correlation_id" in body["error"]


async def test_ingest_rejects_bad_token(client):
    resp = await client.post(
        "/api/v1/integrations/events",
        json={"x": 1},
        headers={"Authorization": "Bearer wrong"},
    )
    assert resp.status_code == 401


async def test_ingest_batch_and_query(client, seeded):
    now = seeded.stack.clock.now()
    events = [
        make_event(i, f"BAG-A-{i:06d}", "BAG_UNLOADED",
                   now - timedelta(minutes=10 - i), flight="BA247")
        for i in range(1, 6)
    ]
    resp = await client.post(
        "/api/v1/integrations/events",
        json={"events": events},
        headers={"Authorization": f"Bearer {seeded.token}"},
    )
    assert resp.status_code == 202
    body = resp.json()
    assert body["accepted"] == 5
    assert body["rejected"] == 0

    # consumer drains in-process; give it a beat then query journeys
    await asyncio.sleep(2.5)
    import sqlalchemy as sa

    from bagflow.modules.journey.models import BagJourney, CanonicalEvent
    from bagflow.shared.db import session_scope

    async with session_scope() as s:
        journeys = (await s.execute(sa.select(BagJourney))).scalars().all()
        assert len(journeys) == 5
        # mid-journey first-seen events are flagged, not claimed confirmed
        # (spec 03 §5: UNRESOLVED_BAG → UNKNOWN confidence → stays EXPECTED)
        assert all(j.journey_status.value == "EXPECTED" for j in journeys)
        ces = (await s.execute(sa.select(CanonicalEvent))).scalars().all()
        assert all(e.confidence.value == "UNKNOWN" for e in ces)


async def test_health_endpoints(client):
    assert (await client.get("/health/live")).status_code == 200
    assert (await client.get("/health/ready")).status_code == 200


async def test_sources_health_endpoint(client, case_env):
    from tests.integration.test_cases import _login  # noqa: F401

    resp = await client.get("/api/v1/integrations/sources")
    assert resp.status_code == 401  # read surface requires auth now
    token = await _login(client, "c@t.dev")
    resp = await client.get(
        "/api/v1/integrations/sources",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    assert any(s["name"] == "synthetic_brs" for s in items)
