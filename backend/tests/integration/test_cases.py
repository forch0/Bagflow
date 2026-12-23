"""Phase 3 gate: assessment → case open → playbook tasks → human commands
→ event-driven verification → escalation sweeper.

Covers doc 07 (case lifecycle, evidence-only RECOVERED), doc 08 (task
flow, sweeper transitions), doc 09 §6-7 (endpoints, idempotency), and
doc 10 (RBAC capabilities + scope).
"""

from datetime import timedelta

import pytest
import sqlalchemy as sa
from argon2 import PasswordHasher
from httpx import ASGITransport, AsyncClient

from bagflow.apps.consumer.main import handle_message
from bagflow.contracts.enums import (
    CaseStatus,
    Role,
    SourceType,
    TaskStatus,
    TaskType,
    TeamType,
)
from bagflow.modules.cases.models import RecoveryCase, RecoveryTask
from bagflow.modules.identity.models import (
    Organisation,
    Team,
    TeamMembership,
    User,
    UserRole,
)
from bagflow.modules.integrations.models import SourceSystem
from bagflow.modules.journey.models import BagJourney
from bagflow.shared.broker import get_broker
from bagflow.shared.db import session_scope
from bagflow.shared.payload_store import get_payload_store
from bagflow.shared.security import hash_token
from bagflow.simulation.seed import DEFAULT_PLAYBOOK
from tests.conftest import Simple, make_event

pytestmark = pytest.mark.asyncio

INBOUND, OUTBOUND = "BA247", "BA081"
ORIGIN, HUB = "JFK", "LHR"
DEV_PASSWORD = "bagflow-dev"


@pytest.fixture
async def case_env(seeded):
    """Extend the seeded domain with playbook, teams, and users."""
    from bagflow.modules.flights.models import Playbook

    ph = PasswordHasher()
    async with session_scope() as s:
        org = (await s.execute(sa.select(Organisation))).scalar_one()
        users = {
            "controller": User(
                organisation_id=org.id, email="c@t.dev",
                display_name="Controller", password_hash=ph.hash(DEV_PASSWORD),
            ),
            "agent": User(
                organisation_id=org.id, email="a@t.dev",
                display_name="Agent", password_hash=ph.hash(DEV_PASSWORD),
            ),
            "admin": User(
                organisation_id=org.id, email="ad@t.dev",
                display_name="Admin", password_hash=ph.hash(DEV_PASSWORD),
            ),
        }
        s.add_all(users.values())
        await s.flush()
        for key, user in users.items():
            role = {
                "controller": Role.CONTROLLER,
                "agent": Role.TRANSFER_AGENT,
                "admin": Role.ADMIN,
            }[key]
            s.add(UserRole(
                user_id=user.id, role=role,
                scope_station_id=seeded.lhr.id if key != "admin" else None,
            ))
        team = Team(
            organisation_id=org.id, station_id=seeded.lhr.id,
            name="Transfer Team A", team_type=TeamType.TRANSFER_BAGGAGE,
        )
        sup = Team(
            organisation_id=org.id, station_id=seeded.lhr.id,
            name="Supervision", team_type=TeamType.SUPERVISION,
        )
        ops = Team(
            organisation_id=org.id, station_id=seeded.lhr.id,
            name="Ops Control", team_type=TeamType.OPS_CONTROL,
        )
        s.add_all([team, sup, ops])
        await s.flush()
        s.add(TeamMembership(team_id=team.id, user_id=users["agent"].id))
        s.add(Playbook(
            station_id=seeded.lhr.id, name="default", version=1,
            definition=DEFAULT_PLAYBOOK,
        ))
        await s.commit()
        seeded.users = users
        seeded.team = team
        seeded.sup_team = sup
    return seeded


async def _login(client, email):
    r = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": DEV_PASSWORD},
    )
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


async def _ingest_and_process(events, source=None):
    broker = get_broker()
    from bagflow.modules.ingestion.service import ingest_batch

    async with session_scope() as s:
        src = source
        if src is None:
            src = (await s.execute(sa.select(SourceSystem))).scalars().first()
        await ingest_batch(
            s, get_payload_store(), broker,
            source=src, items=events, skew_seconds=60,
        )
    for msg in list(broker._topics.get("raw.events.v1", [])):
        await handle_message(broker, msg)


def _at_risk_events(bag: str, now, late_now):
    """Origin acceptance + late unload + gap-skipping sort → CRITICAL."""
    return [
        make_event(90, bag, "BAG_ACCEPTED", now - timedelta(minutes=240),
                   flight=INBOUND, station=ORIGIN),
        make_event(91, bag, "BAG_LOADED", now - timedelta(minutes=200),
                   flight=INBOUND, station=ORIGIN),
        make_event(3, bag, "BAG_UNLOADED", late_now - timedelta(minutes=10),
                   flight=INBOUND),
        make_event(4, bag, "BAG_SORTED", late_now - timedelta(minutes=5),
                   flight=OUTBOUND),
    ]


async def _open_case_via_risk(case_env, bag="BAG-C-000001", client=None):
    """Drive events that produce a HIGH+ assessment → auto case open.

    Without a live app we drain the broker manually; with the `client`
    fixture the embedded consumer processes asynchronously, so we ingest
    over HTTP and poll instead of double-handling the same messages."""
    now = case_env.stack.clock.now()

    async def _send(batch):
        if client is None:
            await _ingest_and_process(batch)
        else:
            r = await client.post(
                "/api/v1/integrations/events", json={"events": batch},
                headers={"Authorization": f"Bearer {case_env.token}"},
            )
            assert r.status_code == 202, r.text

    await _send(_at_risk_events(bag, now, now)[:2])
    case_env.stack.clock.advance(timedelta(minutes=20))
    late = case_env.stack.clock.now()
    await _send(_at_risk_events(bag, now, late)[2:])

    import asyncio

    from bagflow.modules.ingestion.models import RawEvent

    for _ in range(60):
        async with session_scope() as s:
            pending = (
                await s.execute(
                    sa.select(sa.func.count()).select_from(RawEvent).where(
                        RawEvent.processed_at.is_(None)
                    )
                )
            ).scalar_one()
            case = (
                await s.execute(
                    sa.select(RecoveryCase).order_by(RecoveryCase.opened_at)
                )
            ).scalars().first()
        if case is not None and pending == 0:
            return case
        if client is None:
            break
        await asyncio.sleep(0.5)
    return None


async def _open_case_deterministic(case_env, bag="BAG-C-000009"):
    """Case opened directly on a recoverable journey — seeds the
    on_case_open playbook deterministically (no timing dependence)."""
    from bagflow.contracts.enums import ActorType
    from bagflow.modules.cases import engine
    from bagflow.modules.journey.models import Bag
    from bagflow.shared.clock import get_clock

    async with session_scope() as s:
        b = Bag(bag_tag_reference=bag, journey_reference="JR-1")
        s.add(b)
        await s.flush()
        journey = BagJourney(
            bag_id=b.id,
            inbound_flight_id=case_env.inbound.id,
            outbound_flight_id=case_env.outbound.id,
            transfer_station_id=case_env.lhr.id,
            opened_at=get_clock().now(),
        )
        s.add(journey)
        await s.flush()
        case = await engine.open_case(
            s, journey, None, actor_type=ActorType.USER,
            actor_id="test", reason="manual", recoverable=True,
        )
        await s.commit()
        return Simple(id=case.id, journey_id=journey.id)


async def test_high_assessment_opens_case_with_playbook_tasks(case_env):
    """CRITICAL + unrecoverable (minutes to cut-off) → case at P2 with
    the alt-recovery playbook; recoverable seeds on_case_open (06 §7)."""
    case = await _open_case_via_risk(case_env)
    assert case is not None
    assert case.status == CaseStatus.OPEN
    assert case.case_number.startswith("RC-")
    # ~5 min to cut-off → unrecoverable → CRITICAL maps to P2, not P1
    assert case.priority == "P2_HIGH"

    async with session_scope() as s:
        tasks = (
            await s.execute(
                sa.select(RecoveryTask).where(
                    RecoveryTask.recovery_case_id == case.id
                )
            )
        ).scalars().all()
    assert {t.task_type for t in tasks} == {TaskType.ALTERNATIVE_RECOVERY}
    assert all(t.assigned_team_id is not None for t in tasks)
    assert all(t.status == TaskStatus.ASSIGNED for t in tasks)
    assert all(t.acknowledge_by_at is not None for t in tasks)

    # recoverable path seeds the investigation playbook instead
    async with session_scope() as s:
        from bagflow.modules.cases import engine

        c = await s.get(RecoveryCase, case.id)
        journey = (await s.execute(
            sa.select(BagJourney).where(BagJourney.id == c.bag_journey_id)
        )).scalar_one()
        # seeding with recoverable=True takes the on_case_open playbook
        tasks = await engine.seed_tasks(
            s, c, journey, True, case_env.stack.clock.now()
        )
        await s.commit()
    assert {t.task_type for t in tasks} == {
        TaskType.INVESTIGATE_LAST_EVENT, TaskType.VERIFY_SOURCE_RECORD,
    }

    # a second assessment must not create a second case (doc 07 §1)
    case_env.stack.clock.advance(timedelta(minutes=5))
    await _ingest_and_process([
        make_event(9, "BAG-C-000001", "BAG_TRANSFER_RECEIVED",
                   case_env.stack.clock.now() - timedelta(minutes=3),
                   flight=OUTBOUND),
    ])
    async with session_scope() as s:
        cases = (await s.execute(sa.select(RecoveryCase))).scalars().all()
    assert len(cases) == 1


async def test_evidence_event_verifies_case(case_env):
    """A claimed resolution parks at AWAITING_VERIFICATION; an
    authoritative BAG_LOADING_CONFIRMED completes RECOVERED (07 §2)."""
    case = await _open_case_via_risk(case_env, "BAG-C-000002")
    async with session_scope() as s:
        from bagflow.contracts.enums import ResolutionCode
        from bagflow.modules.cases import engine

        c = await s.get(RecoveryCase, case.id)
        await engine.resolve(
            s, c, actor_id="test", resolution_code=ResolutionCode.LOADED_ON_FLIGHT,
            note="loader confirmed at pier",
        )
        await s.commit()
        assert c.status == CaseStatus.AWAITING_VERIFICATION

    await _ingest_and_process([
        make_event(12, "BAG-C-000002", "BAG_LOADING_CONFIRMED",
                   case_env.stack.clock.now() - timedelta(minutes=1),
                   flight=OUTBOUND),
    ])
    async with session_scope() as s:
        c = await s.get(RecoveryCase, case.id)
        assert c.status == CaseStatus.RECOVERED
        assert c.verification_event_id is not None


async def test_sweeper_escalations(case_env):
    """ack breach → task+case ESCALATED; departed flight + unverified
    claim → MISSED_CONNECTION (doc 08 §4)."""
    from bagflow.modules.cases.sweeper import sweep_once

    case = await _open_case_via_risk(case_env, "BAG-C-000003")
    case_env.stack.clock.advance(timedelta(minutes=10))  # past ack_by(5m)
    async with session_scope() as s:
        counts = await sweep_once(s)
        await s.commit()
    assert counts["ack_breaches"] >= 1

    async with session_scope() as s:
        c = await s.get(RecoveryCase, case.id)
        assert c.status == CaseStatus.ESCALATED
        tasks = (
            await s.execute(
                sa.select(RecoveryTask).where(
                    RecoveryTask.recovery_case_id == case.id,
                    RecoveryTask.status == TaskStatus.ESCALATED,
                )
            )
        ).scalars().all()
        assert len(tasks) >= 1

        # claim resolution, mark flight departed → unverified sweep
        from bagflow.contracts.enums import FlightStatus, ResolutionCode
        from bagflow.modules.cases import engine
        from bagflow.modules.flights.models import Flight

        await engine.resolve(
            s, c, actor_id="test",
            resolution_code=ResolutionCode.LOADED_ON_FLIGHT, note="claimed",
        )
        flight = (await s.execute(
            sa.select(Flight).where(Flight.flight_number == OUTBOUND)
        )).scalar_one()
        flight.flight_status = FlightStatus.DEPARTED
        await s.commit()
        counts = await sweep_once(s)
        await s.commit()
        assert counts["missed_verifications"] >= 1
        c = await s.get(RecoveryCase, case.id)
        assert c.status == CaseStatus.MISSED_CONNECTION


@pytest.fixture
async def client(case_env):
    from bagflow.shared.config import get_settings

    get_settings.cache_clear()
    from bagflow.apps.api.main import create_app

    app = create_app()
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as c:
            yield c


async def test_case_command_endpoints_and_idempotency(client, case_env):
    """Login → queue → acknowledge → assign → comment → resolve →
    verify(404-safe) — with Idempotency-Key replay (doc 09 §1)."""
    case = await _open_case_via_risk(case_env, "BAG-C-000004", client=client)
    token = await _login(client, "c@t.dev")
    auth = {"Authorization": f"Bearer {token}"}

    q = await client.get("/api/v1/recovery-cases", headers=auth)
    assert q.status_code == 200
    assert any(i["id"] == str(case.id) for i in q.json()["items"])

    detail = await client.get(f"/api/v1/recovery-cases/{case.id}", headers=auth)
    assert detail.status_code == 200
    assert detail.json()["latest_assessment"]["risk_category"] in ("HIGH", "CRITICAL")
    assert len(detail.json()["tasks"]) >= 1

    idem = {"Idempotency-Key": "ack-1", **auth}
    r1 = await client.post(
        f"/api/v1/recovery-cases/{case.id}/acknowledge", headers=idem
    )
    assert r1.status_code == 200, r1.text
    r2 = await client.post(
        f"/api/v1/recovery-cases/{case.id}/acknowledge", headers=idem
    )
    assert r2.status_code == 200
    assert r2.json().get("idempotent_replay") is True

    r = await client.post(
        f"/api/v1/recovery-cases/{case.id}/assign", headers=auth,
        json={"team_id": str(case_env.team.id), "reason": "first response"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["assigned_team_id"] == str(case_env.team.id)

    r = await client.post(
        f"/api/v1/recovery-cases/{case.id}/comments", headers=auth,
        json={"body": "calling ramp now"},
    )
    assert r.status_code == 201

    r = await client.post(
        f"/api/v1/recovery-cases/{case.id}/resolve", headers=auth,
        json={"resolution_code": "LOADED_ON_FLIGHT", "note": "claimed"},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "AWAITING_VERIFICATION"

    evs = await client.get(
        f"/api/v1/recovery-cases/{case.id}/events", headers=auth
    )
    kinds = [e["event_kind"] for e in evs.json()["items"]]
    assert "CASE_OPENED" in kinds and "CASE_ACKNOWLEDGED" in kinds


async def test_rbac_and_task_scope(client, case_env):
    """Agent cannot create a case (403) nor act on another team's task;
    can accept+complete own team's task (doc 08 §3, 10 §3)."""
    case = await _open_case_deterministic(case_env, "BAG-C-000005")
    agent = await _login(client, "a@t.dev")
    ctrl = await _login(client, "c@t.dev")
    agent_auth = {"Authorization": f"Bearer {agent}"}
    ctrl_auth = {"Authorization": f"Bearer {ctrl}"}

    async with session_scope() as s:
        journey = (await s.execute(sa.select(BagJourney))).scalar_one()
        own_task = (await s.execute(
            sa.select(RecoveryTask).where(
                RecoveryTask.task_type == TaskType.INVESTIGATE_LAST_EVENT
            )
        )).scalar_one()
        other_task = (await s.execute(
            sa.select(RecoveryTask).where(
                RecoveryTask.task_type == TaskType.VERIFY_SOURCE_RECORD
            )
        )).scalar_one()

    r = await client.post(
        "/api/v1/recovery-cases", headers=agent_auth,
        json={"bag_journey_id": str(journey.id), "reason": "x"},
    )
    assert r.status_code == 403

    r = await client.post(
        f"/api/v1/tasks/{other_task.id}/accept", headers=agent_auth
    )
    assert r.status_code == 403

    r = await client.post(
        f"/api/v1/tasks/{own_task.id}/accept", headers=agent_auth
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ACKNOWLEDGED"

    r = await client.post(
        f"/api/v1/tasks/{own_task.id}/start", headers=agent_auth
    )
    assert r.status_code == 200
    assert r.json()["status"] == "IN_PROGRESS"

    r = await client.post(
        f"/api/v1/tasks/{own_task.id}/complete", headers=agent_auth,
        json={"note": "found on pier 4"},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "COMPLETED"

    # CONFIRM_LOADING requires evidence (doc 08 §1)
    r = await client.post(
        "/api/v1/tasks", headers=ctrl_auth,
        json={"recovery_case_id": str(case.id),
              "task_type": "CONFIRM_LOADING"},
    )
    assert r.status_code == 201
    tid = r.json()["id"]
    r = await client.post(
        f"/api/v1/tasks/{tid}/complete", headers=ctrl_auth,
        json={"note": "loaded it"},
    )
    assert r.status_code == 400


async def test_unauthenticated_and_scope(client, case_env):
    """No token → 401; valid token but out-of-scope station → 404."""
    r = await client.get("/api/v1/recovery-cases")
    assert r.status_code == 401

    case = await _open_case_via_risk(case_env, "BAG-C-000006", client=client)
    # manager/analyst-scoped user without LHR scope sees 404 not the case
    ph = PasswordHasher()
    async with session_scope() as s:
        org = (await s.execute(sa.select(Organisation))).scalar_one()
        u = User(
            organisation_id=org.id, email="outsider@t.dev",
            display_name="Outsider", password_hash=ph.hash(DEV_PASSWORD),
        )
        s.add(u)
        await s.flush()
        s.add(UserRole(
            user_id=u.id, role=Role.CONTROLLER,
            scope_station_id=case_env.jfk.id,  # JFK scope, not LHR
        ))
        s.add(SourceSystem(
            organisation_id=org.id, name="extra_src",
            source_type=SourceType.BRS, token_hash=hash_token("x"),
        ))
        await s.commit()

    token = await _login(client, "outsider@t.dev")
    auth = {"Authorization": f"Bearer {token}"}
    r = await client.get(f"/api/v1/recovery-cases/{case.id}", headers=auth)
    assert r.status_code == 404
    q = await client.get("/api/v1/recovery-cases", headers=auth)
    assert all(i["id"] != str(case.id) for i in q.json()["items"])
