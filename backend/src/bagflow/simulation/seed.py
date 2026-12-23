"""Seed data (doc 13 §5): orgs, stations, users/roles, teams, sources,
station config, playbook, flights for the demo scenario.

Run: python -m bagflow.simulation.seed
Dev credentials are printed once — dev only.
"""

import asyncio
import logging
from datetime import timedelta
from uuid import UUID

import sqlalchemy as sa
from argon2 import PasswordHasher

from bagflow.contracts.enums import (
    OrganisationType,
    Role,
    SourceType,
    TeamType,
)
from bagflow.modules.flights.models import Flight, Playbook, StationProcessConfig
from bagflow.modules.identity.models import (
    Organisation,
    Station,
    Team,
    TeamMembership,
    User,
    UserRole,
)
from bagflow.modules.integrations.models import SourceSystem
from bagflow.shared.clock import get_clock
from bagflow.shared.db import create_schema, init_engine, session_scope
from bagflow.shared.security import hash_token, new_source_token

log = logging.getLogger(__name__)

DEV_PASSWORD = "bagflow-dev"  # noqa: S105 — documented dev credential

DEFAULT_MILESTONE_WINDOWS = {
    "milestones": [
        {"type": "BAG_UNLOADED", "due_min_after_inbound_arrival": 20},
        {"type": "BAG_TRANSFER_DELIVERED", "due_min_after_prev": 15},
        {"type": "BAG_TRANSFER_RECEIVED", "due_min_after_prev": 10},
        {"type": "BAG_SORTED", "due_min_after_prev": 15},
        {"type": "BAG_SENT_TO_LOADING", "due_min_before_cutoff": 15},
        {"type": "BAG_LOADING_CONFIRMED", "due_min_before_cutoff": 0},
    ]
}

DEFAULT_RISK_THRESHOLDS = {
    "category_boundaries": {"ELEVATED": 25, "HIGH": 50, "CRITICAL": 75},
    "case_open_threshold": 50,
    "weights": {
        "CUTOFF_PRESSURE": {"lt15": 40, "lt30": 20, "lt45": 10},
        "MISSING_TRANSFER_EVENT": {"base": 25, "per_extra": 10, "max": 40},
        "INBOUND_DELAY": 15,
        "INCOMPLETE_SEQUENCE": 15,
        "NO_CONFIRMED_EVENT": 20,
        "STALE_SOURCE": 10,
        "FEASIBILITY_MARGIN": 20,
        "RECOVERY_IN_PROGRESS": -15,
    },
    "hysteresis": 5,
    "median_transfer_min": 45,
    "min_intervention_min": 20,
}

DEFAULT_ESCALATION_POLICY = {
    "ack_within_min": 5,
    "review_sweep_seconds": 30,
    "chain": ["assignee", "team_supervisor", "station_controller", "org_admin"],
}

DEFAULT_PLAYBOOK = {
    "on_case_open": [
        {"task_type": "INVESTIGATE_LAST_EVENT", "team_type": "TRANSFER_BAGGAGE",
         "ack_within_min": 5, "due_min_before_cutoff": 20},
        {"task_type": "VERIFY_SOURCE_RECORD", "team_type": "SUPERVISION",
         "ack_within_min": 10},
    ],
    "on_unrecoverable": [
        {"task_type": "ALTERNATIVE_RECOVERY", "team_type": "OPS_CONTROL",
         "ack_within_min": 5},
    ],
}

SOURCE_TOKENS: dict[str, str] = {}  # name -> plaintext token (dev only)


async def seed(database_url: str) -> dict[str, UUID]:
    init_engine(database_url)
    await create_schema()
    now = get_clock().now()
    ph = PasswordHasher()

    async with session_scope() as s:
        if (await s.execute(sa.select(Organisation))).first():
            log.info("seed skipped: organisations already exist")
            return {}

        airline = Organisation(
            name="Synthetic Airways", organisation_type=OrganisationType.AIRLINE
        )
        airport = Organisation(
            name="Synthetic Airport Ops",
            organisation_type=OrganisationType.AIRPORT_OPERATOR,
        )
        handler = Organisation(
            name="Synthetic Handling Co",
            organisation_type=OrganisationType.GROUND_HANDLER,
        )
        platform = Organisation(
            name="BagFlow Platform", organisation_type=OrganisationType.PLATFORM_ADMIN
        )
        s.add_all([airline, airport, handler, platform])

        lhr = Station(
            airport_code="LHR", name="London Heathrow (synthetic)",
            timezone="Europe/London",
        )
        jfk = Station(
            airport_code="JFK", name="New York JFK (synthetic)",
            timezone="America/New_York",
        )
        s.add_all([lhr, jfk])
        await s.flush()

        def mkuser(org, email, name):
            return User(
                organisation_id=org, email=email,
                display_name=name, password_hash=ph.hash(DEV_PASSWORD),
            )

        users = {
            "controller": mkuser(airport.id, "controller@bagflow.dev", "Casey Controller"),
            "agent": mkuser(handler.id, "agent@bagflow.dev", "Alex Agent"),
            "supervisor": mkuser(handler.id, "supervisor@bagflow.dev", "Sam Supervisor"),
            "manager": mkuser(airline.id, "manager@bagflow.dev", "Morgan Manager"),
            "analyst": mkuser(airport.id, "analyst@bagflow.dev", "Andy Analyst"),
            "admin": mkuser(platform.id, "admin@bagflow.dev", "Ada Admin"),
        }
        s.add_all(users.values())
        await s.flush()

        role_map = {
            "controller": Role.CONTROLLER, "agent": Role.TRANSFER_AGENT,
            "supervisor": Role.HANDLER_SUPERVISOR, "manager": Role.STATION_OPS_MANAGER,
            "analyst": Role.ANALYST, "admin": Role.ADMIN,
        }
        for key, user in users.items():
            s.add(UserRole(user_id=user.id, role=role_map[key],
                           scope_station_id=lhr.id if key != "admin" else None))

        teams = {
            "transfer_a": Team(organisation_id=handler.id, station_id=lhr.id,
                               name="Transfer Team A", team_type=TeamType.TRANSFER_BAGGAGE),
            "transfer_b": Team(organisation_id=handler.id, station_id=lhr.id,
                               name="Transfer Team B", team_type=TeamType.TRANSFER_BAGGAGE),
            "supervision": Team(organisation_id=handler.id, station_id=lhr.id,
                                name="Supervision", team_type=TeamType.SUPERVISION),
            "ops_control": Team(organisation_id=airport.id, station_id=lhr.id,
                                name="Ops Control", team_type=TeamType.OPS_CONTROL),
        }
        s.add_all(teams.values())
        await s.flush()
        s.add_all([
            TeamMembership(team_id=teams["transfer_a"].id, user_id=users["agent"].id),
            TeamMembership(team_id=teams["supervision"].id, user_id=users["supervisor"].id,
                           is_supervisor=True),
        ])

        for name, stype in {
            "synthetic_brs": SourceType.BRS,
            "synthetic_bhs": SourceType.BHS,
            "mock_flight_provider": SourceType.FLIGHT_PROVIDER,
            "mock_handler_tasks": SourceType.HANDLER_TASK,
        }.items():
            token = new_source_token()
            SOURCE_TOKENS[name] = token
            s.add(SourceSystem(
                organisation_id=platform.id, name=name, source_type=stype,
                token_hash=hash_token(token),
            ))

        s.add(StationProcessConfig(
            station_id=lhr.id,
            min_connection_time_min=45,
            bag_cutoff_before_dep_min=30,
            transfer_milestone_windows=DEFAULT_MILESTONE_WINDOWS,
            risk_thresholds=DEFAULT_RISK_THRESHOLDS,
            escalation_policy=DEFAULT_ESCALATION_POLICY,
        ))
        s.add(Playbook(
            station_id=lhr.id, name="default", version=1, definition=DEFAULT_PLAYBOOK,
        ))

        dep = now + timedelta(minutes=55)
        inbound = Flight(
            flight_number="BA247", operating_carrier="BA",
            origin_station_id=jfk.id, destination_station_id=lhr.id,
            scheduled_departure_at=dep - timedelta(hours=7, minutes=30),
            scheduled_arrival_at=dep - timedelta(minutes=70),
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

    for name, token in SOURCE_TOKENS.items():
        print(f"SOURCE TOKEN {name}: {token}")

    import json
    from pathlib import Path

    token_file = Path("var/source-tokens.json")
    token_file.parent.mkdir(parents=True, exist_ok=True)
    token_file.write_text(json.dumps(SOURCE_TOKENS, indent=2))
    print(f"wrote {token_file}")
    return {}


if __name__ == "__main__":
    from bagflow.shared.config import get_settings
    from bagflow.shared.logging import configure_logging

    configure_logging("INFO", service="seed")
    asyncio.run(seed(get_settings().database_url))
