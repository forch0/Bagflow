"""Phase 5 security suite (doc 14 §4): cross-tenant attempts, role
escalation, credential failures, audit tamper, log denylist, rate-limit
trips, idempotency-key confusion, refresh-token rotation abuse.
"""

import logging

import pytest
import sqlalchemy as sa
from httpx import ASGITransport, AsyncClient

from bagflow.contracts.enums import ActorType, JourneyStatus
from bagflow.modules.cases.models import RecoveryCase
from bagflow.modules.identity.models import RefreshToken
from bagflow.modules.journey.models import Bag, BagJourney
from bagflow.modules.system.models import AuditRecord
from bagflow.shared import audit
from bagflow.shared.db import session_scope
from tests.integration.test_cases import _login

pytestmark = pytest.mark.asyncio

DEV_PASSWORD = "bagflow-dev"


def _app():
    """Fresh app bound to the current env (rate-limit tuning tests)."""
    from bagflow.shared.config import get_settings

    get_settings.cache_clear()
    from bagflow.apps.api.main import create_app

    return create_app()


# ------------------------------------------------------------- credentials


async def test_bad_login_credentials(client, case_env):
    r = await client.post(
        "/api/v1/auth/login",
        json={"email": "c@t.dev", "password": "wrong"},
    )
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHENTICATED"


async def test_garbage_bearer_rejected(client, case_env):
    r = await client.get(
        "/api/v1/recovery-cases",
        headers={"Authorization": "Bearer not.a.jwt"},
    )
    assert r.status_code == 401


async def test_unauthenticated_reads_all_401(client, case_env):
    """Every read surface rejects anonymous callers (doc 10)."""
    for path in [
        "/api/v1/recovery-cases",
        "/api/v1/flights",
        "/api/v1/integrations/sources",
        "/api/v1/integrations/quarantine",
        "/api/v1/events/stream",
        "/api/v1/admin/audit",
        "/api/v1/analytics/transfer-performance",
    ]:
        r = await client.get(path)
        assert r.status_code == 401, path


# ------------------------------------------------------------- escalation


async def test_agent_cannot_open_assign_or_admin(client, case_env):
    """TRANSFER_AGENT lacks cases:create/cases:assign/admin caps."""
    token = await _login(client, "a@t.dev")
    auth = {"Authorization": f"Bearer {token}"}

    r = await client.post(
        "/api/v1/recovery-cases",
        json={"bag_journey_id": "00000000-0000-0000-0000-000000000000",
              "reason": "x"},
        headers=auth,
    )
    assert r.status_code == 403

    r = await client.post(
        "/api/v1/admin/journeys/rebuild",
        json={"station_id": str(case_env.lhr.id)},
        headers=auth,
    )
    assert r.status_code == 403

    # scoped role: audit is own-scope only (09 §9) — allowed but clamped
    # to actor_id == self
    r = await client.get("/api/v1/admin/audit", headers=auth)
    assert r.status_code == 200
    from bagflow.modules.identity.models import User

    async with session_scope() as s:
        agent_id = str(
            (
                await s.execute(sa.select(User).where(User.email == "a@t.dev"))
            ).scalar_one().id
        )
    assert all(i["actor_id"] == agent_id for i in r.json()["items"])


async def test_forged_role_claims_ignored(client, case_env):
    """A client-supplied role hint must not elevate privileges — the
    server derives roles from stored user_roles rows only."""
    from bagflow.shared.config import get_settings
    from bagflow.shared.security import mint_access_token

    s = get_settings()
    forged = mint_access_token(
        user_id=case_env.users["agent"].id,
        org_id=case_env.users["agent"].organisation_id,
        roles=[{"role": "ADMIN", "station": None, "area": None}],
        secret=s.jwt_secret, alg=s.jwt_alg,
        ttl_seconds=900,
    )
    r = await client.get(
        "/api/v1/admin/audit",
        headers={"Authorization": f"Bearer {forged}"},
    )
    # capabilities come from DB user_roles, not token claims — the forged
    # ADMIN gets only the agent's own-scope audit view (09 §9)
    assert r.status_code == 200
    agent_id = str(case_env.users["agent"].id)
    assert all(i["actor_id"] == agent_id for i in r.json()["items"])


# ------------------------------------------------------------- cross-scope


async def test_cross_station_case_invisible(client, case_env):
    """An LHR-scoped controller gets 404 (not 403) on a JFK case and it
    never appears in the queue (doc 10 §4)."""
    # build an out-of-scope journey + case directly
    async with session_scope() as s:
        bag = Bag(bag_tag_reference="BAG-X-000001",
                  journey_reference=None, origin_station_id=None,
                  final_destination=None)
        s.add(bag)
        await s.flush()
        journey = BagJourney(
            bag_id=bag.id, transfer_station_id=case_env.jfk.id,
            journey_status=JourneyStatus.IN_PROGRESS,
            opened_at=case_env.stack.clock.now(),
        )
        s.add(journey)
        await s.flush()
        from bagflow.modules.cases import engine

        case = await engine.open_case(
            s, journey, None,
            actor_type=ActorType.SYSTEM, actor_id="test",
        )
        await s.commit()
        case_id = str(case.id)

    token = await _login(client, "c@t.dev")
    auth = {"Authorization": f"Bearer {token}"}

    r = await client.get(f"/api/v1/recovery-cases/{case_id}", headers=auth)
    assert r.status_code == 404

    r = await client.get("/api/v1/recovery-cases", headers=auth)
    assert r.status_code == 200
    ids = [i["id"] for i in r.json()["items"]]
    assert case_id not in ids

    # journey + flight reads are scoped the same way
    async with session_scope() as s:
        jid = (
            await s.execute(
                sa.select(RecoveryCase.bag_journey_id).where(
                    RecoveryCase.id == case.id
                )
            )
        ).scalar_one()
    r = await client.get(f"/api/v1/bag-journeys/{jid}", headers=auth)
    assert r.status_code == 404

    # admin (unscoped) sees it fine
    admin = await _login(client, "ad@t.dev")
    r = await client.get(
        f"/api/v1/recovery-cases/{case_id}",
        headers={"Authorization": f"Bearer {admin}"},
    )
    assert r.status_code == 200


async def test_cross_station_write_blocked(client, case_env):
    """Scoped principal cannot comment on an out-of-scope case either."""
    async with session_scope() as s:
        bag = Bag(bag_tag_reference="BAG-X-000002",
                  journey_reference=None, origin_station_id=None,
                  final_destination=None)
        s.add(bag)
        await s.flush()
        journey = BagJourney(
            bag_id=bag.id, transfer_station_id=case_env.jfk.id,
            journey_status=JourneyStatus.IN_PROGRESS,
            opened_at=case_env.stack.clock.now(),
        )
        s.add(journey)
        await s.flush()
        from bagflow.modules.cases import engine

        case = await engine.open_case(
            s, journey, None,
            actor_type=ActorType.SYSTEM, actor_id="test",
        )
        await s.commit()
        case_id = str(case.id)

    token = await _login(client, "c@t.dev")
    r = await client.post(
        f"/api/v1/recovery-cases/{case_id}/comments",
        json={"body": "cross-tenant write"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code in (403, 404)


# ------------------------------------------------------------- tampering


async def test_audit_append_only(case_env):
    """UPDATE/DELETE on audit_records is rejected at the ORM layer; in
    production the app DB role lacks the grants (doc 14 §4)."""
    from bagflow.modules.system.models import AuditImmutableError

    async with session_scope() as s:
        rec = await audit.audit(
            s,
            actor_type=ActorType.USER, actor_id="test",
            action="TEST", entity_type="X", entity_id="1",
        )
        await s.commit()
        rid = rec.id

    async with session_scope() as s:
        rec = await s.get(AuditRecord, rid)
        rec.action = "TAMPERED"
        with pytest.raises(AuditImmutableError):
            await s.flush()
        await s.rollback()

    async with session_scope() as s:
        rec = await s.get(AuditRecord, rid)
        await s.delete(rec)
        with pytest.raises(AuditImmutableError):
            await s.flush()
        await s.rollback()


async def test_log_denylist_redacts(case_env):
    """Denylisted fields never reach log output (doc 14 §1)."""
    from bagflow.shared.logging import RedactingFilter

    record = logging.LogRecord(
        name="test", level=logging.INFO, pathname="", lineno=0,
        msg="ingested %(payload)s for %(bag_tag_reference)s",
        args={
            "payload": {"raw": "bytes"},
            "bag_tag_reference": "BAG-SECRET-001",
        },
        exc_info=None,
    )
    record.password = "hunter2"
    RedactingFilter().filter(record)
    rendered = record.getMessage()
    assert "BAG-SECRET-001" not in rendered
    assert record.password == "[REDACTED]"
    assert "[REDACTED]" in rendered


# ------------------------------------------------------------- rate limits


async def test_user_rate_limit_trips(case_env, monkeypatch):
    """300/min default — set to 3 via env; 4th request 429s with
    Retry-After (09 §11)."""
    monkeypatch.setenv("RATE_LIMIT_USER_PER_MINUTE", "3")
    app = _app()
    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as c:
            token = await _login(c, "c@t.dev")
            auth = {"Authorization": f"Bearer {token}"}
            responses = [
                await c.get("/api/v1/recovery-cases", headers=auth)
                for _ in range(4)
            ]
    assert [r.status_code for r in responses] == [200, 200, 200, 429]
    assert "retry-after" in {
        k.lower(): v for k, v in responses[3].headers.items()
    }
    assert responses[3].json()["error"]["code"] == "RATE_LIMITED"


async def test_login_brute_force_limited(case_env, monkeypatch):
    """The login endpoint has a strict per-IP bucket."""
    monkeypatch.setenv("RATE_LIMIT_STRICT_PER_MINUTE", "3")
    app = _app()
    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as c:
            codes = [
                (await c.post("/api/v1/auth/login", json={
                    "email": "c@t.dev", "password": "wrong",
                })).status_code
                for _ in range(5)
            ]
    assert 429 in codes


# ------------------------------------------------------------- idempotency


async def test_idempotency_key_confusion(client, case_env):
    """Same key + different body → 409; replayed same body → stored
    response (doc 09 §1, 14 §4)."""
    async with session_scope() as s:
        bag = Bag(bag_tag_reference="BAG-X-000003",
                  journey_reference=None, origin_station_id=None,
                  final_destination=None)
        s.add(bag)
        await s.flush()
        journey = BagJourney(
            bag_id=bag.id, transfer_station_id=case_env.lhr.id,
            journey_status=JourneyStatus.IN_PROGRESS,
            opened_at=case_env.stack.clock.now(),
        )
        s.add(journey)
        await s.commit()
        jid = str(journey.id)

    token = await _login(client, "c@t.dev")
    auth = {"Authorization": f"Bearer {token}"}
    body = {"bag_journey_id": jid, "reason": "first"}

    r1 = await client.post(
        "/api/v1/recovery-cases", json=body,
        headers={**auth, "Idempotency-Key": "key-1"},
    )
    assert r1.status_code == 201

    r2 = await client.post(
        "/api/v1/recovery-cases", json=body,
        headers={**auth, "Idempotency-Key": "key-1"},
    )
    assert r2.status_code == 201
    assert r2.json()["idempotent_replay"] is True
    assert r2.json()["id"] == r1.json()["id"]

    r3 = await client.post(
        "/api/v1/recovery-cases",
        json={"bag_journey_id": jid, "reason": "different"},
        headers={**auth, "Idempotency-Key": "key-1"},
    )
    assert r3.status_code == 409


# ------------------------------------------------------------- refresh


async def test_refresh_rotation_and_reuse(client, case_env):
    """Refresh rotates; reusing a rotated token revokes the family
    (theft signal) — both old and new refresh die."""
    r = await client.post(
        "/api/v1/auth/login",
        json={"email": "c@t.dev", "password": DEV_PASSWORD},
    )
    assert r.status_code == 200
    refresh1 = r.json()["refresh_token"]

    r = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": refresh1}
    )
    assert r.status_code == 200
    refresh2 = r.json()["refresh_token"]
    assert refresh2 != refresh1
    new_access = r.json()["access_token"]
    r = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {new_access}"},
    )
    assert r.status_code == 200

    # attacker replays the old token → family revoked
    r = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": refresh1}
    )
    assert r.status_code == 401

    # the legitimate user's rotated token is dead too (revoked family)
    r = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": refresh2}
    )
    assert r.status_code == 401

    async with session_scope() as s:
        rows = (
            await s.execute(
                sa.select(RefreshToken).where(
                    RefreshToken.user_id == case_env.users["controller"].id
                )
            )
        ).scalars().all()
    assert all(r.revoked_at is not None for r in rows)


async def test_garbage_refresh_rejected(client, case_env):
    r = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": "bf_ref_nope"}
    )
    assert r.status_code == 401
