"""Shared fixtures: shared in-memory SQLite, memory broker, FS payload store,
deterministic clock. No Docker required."""

from datetime import UTC, datetime, timedelta

import pytest

TEST_PAYLOAD_DIR = "var/test-raw-payloads"


@pytest.fixture
def settings_env(monkeypatch, tmp_path):
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'bagflow-test.db'}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("BROKER_BACKEND", "memory")
    monkeypatch.setenv("EMBEDDED_CONSUMER", "1")
    monkeypatch.setenv("PAYLOAD_STORE", "filesystem")
    monkeypatch.setenv("PAYLOAD_DIR", str(tmp_path / "raw"))
    monkeypatch.setenv("AUTO_CREATE_SCHEMA", "1")
    from bagflow.shared.config import get_settings

    get_settings.cache_clear()
    yield get_settings()
    get_settings.cache_clear()


@pytest.fixture
async def stack(settings_env, tmp_path):
    """Full in-process stack: engine + schema + memory broker + FS store."""
    from bagflow.shared.broker import init_broker
    from bagflow.shared.clock import FixedClock, set_clock
    from bagflow.shared.clock import set_clock as _set
    from bagflow.shared.db import create_schema, drop_schema, init_engine
    from bagflow.shared.payload_store import init_payload_store

    init_engine(settings_env.database_url)
    await create_schema()
    broker = init_broker("memory")
    from bagflow.shared.ratelimit import get_rate_limiter

    get_rate_limiter().reset()  # process-global; isolate per test
    store = init_payload_store("filesystem", payload_dir=str(tmp_path / "raw"))
    clock = FixedClock(datetime(2026, 12, 22, 18, 50, tzinfo=UTC))
    set_clock(clock)
    yield Simple(broker=broker, store=store, clock=clock)
    await broker.close()
    await drop_schema()
    _set(__import__("bagflow.shared.clock", fromlist=["SystemClock"]).SystemClock())


class Simple:
    def __init__(self, **kw):
        self.__dict__.update(kw)


@pytest.fixture
async def seeded(stack):
    """Seed minimal domain: station, source w/ token, flights, config."""

    from bagflow.contracts.enums import OrganisationType, SourceType
    from bagflow.modules.flights.models import Flight, StationProcessConfig
    from bagflow.modules.identity.models import Organisation, Station
    from bagflow.modules.integrations.models import SourceSystem
    from bagflow.shared.db import session_scope
    from bagflow.shared.security import hash_token
    from bagflow.simulation.seed import (
        DEFAULT_ESCALATION_POLICY,
        DEFAULT_MILESTONE_WINDOWS,
        DEFAULT_RISK_THRESHOLDS,
    )

    token = "bf_src_testtoken123"
    async with session_scope() as s:
        org = Organisation(name="TestAir", organisation_type=OrganisationType.AIRLINE)
        lhr = Station(airport_code="LHR", name="Heathrow", timezone="Europe/London")
        jfk = Station(airport_code="JFK", name="JFK", timezone="America/New_York")
        s.add_all([org, lhr, jfk])
        await s.flush()
        src = SourceSystem(
            organisation_id=org.id, name="synthetic_brs",
            source_type=SourceType.BRS, token_hash=hash_token(token),
        )
        s.add(src)
        s.add(StationProcessConfig(
            station_id=lhr.id,
            transfer_milestone_windows=DEFAULT_MILESTONE_WINDOWS,
            risk_thresholds=DEFAULT_RISK_THRESHOLDS,
            escalation_policy=DEFAULT_ESCALATION_POLICY,
        ))
        dep = stack.clock.now() + timedelta(minutes=55)
        inbound = Flight(
            flight_number="BA247", operating_carrier="BA",
            origin_station_id=jfk.id, destination_station_id=lhr.id,
            scheduled_departure_at=dep - timedelta(hours=7),
            scheduled_arrival_at=dep - timedelta(minutes=75),
            actual_arrival_at=dep - timedelta(minutes=75),
        )
        outbound = Flight(
            flight_number="BA081", operating_carrier="BA",
            origin_station_id=lhr.id, destination_station_id=jfk.id,
            scheduled_departure_at=dep, estimated_departure_at=dep,
            baggage_cutoff_at=dep - timedelta(minutes=30),
        )
        s.add_all([inbound, outbound])
        await s.commit()
        return Simple(stack=stack, token=token, source=src,
                      lhr=lhr, jfk=jfk, inbound=inbound, outbound=outbound)


def make_event(
    seq: int, bag: str | None, etype: str, when: datetime, *,
    flight: str | None = "BA081", station: str = "LHR",
    source: str = "synthetic_brs", location: str | None = None,
    attributes: dict | None = None,
) -> dict:
    return {
        "event_id": f"evt-{seq:05d}",
        "event_type": etype,
        "schema_version": "1.0",
        "bag_reference": bag,
        "flight_reference": flight,
        "station": station,
        "event_time": when.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "source": {"system": source, "event_id": f"{source}-{seq:05d}"},
        "location_reference": location,
        "confidence": "SOURCE_CONFIRMED",
        "attributes": attributes or {},
    }
