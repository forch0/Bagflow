"""Synthetic event generator (doc 13 §2): deterministic event plans for the
demo scenario. Emits envelopes through the real ingestion API so nothing
bypasses the pipeline.
"""

import random
from datetime import UTC, datetime, timedelta
from typing import Any

# journey-start events happen at origin on the inbound flight
ORIGIN_CHAIN = [
    ("BAG_ACCEPTED", "CHECKIN_HALL", "synthetic_brs"),
    ("BAG_LOADED", "STAND_44", "synthetic_brs"),
]

# milestone order for a normal transfer at the hub
MILESTONE_CHAIN = [
    ("BAG_UNLOADED", "ARRIVAL_RAMP", "synthetic_bhs"),
    ("BAG_TRANSFER_DELIVERED", "TRANSFER_INFEED", "synthetic_bhs"),
    ("BAG_TRANSFER_RECEIVED", "TRANSFER_AREA_A", "synthetic_brs"),
    ("BAG_SORTED", "SORTER_PIER_2", "synthetic_bhs"),
    ("BAG_SENT_TO_LOADING", "LOADING_STAND_12", "synthetic_bhs"),
    ("BAG_LOADING_CONFIRMED", "STAND_12", "synthetic_brs"),
]


class ScenarioPlan:
    """Deterministic event plan for the §17 scenario.

    now = sim start (T-55 to departure). Inbound BA247 landed ~T-75.
    """

    def __init__(
        self,
        *,
        seed: int = 42,
        now: datetime | None = None,
        total_bags: int = 184,
        missing_transfer_event: int = 8,
        incomplete_sequence: int = 4,
    ):
        self.rng = random.Random(seed)
        self.now = now or datetime.now(UTC)
        self.station = "LHR"
        self.origin_station = "JFK"
        self.inbound_flight = "BA247"
        self.outbound_flight = "BA081"
        self.outbound_etd = self.now + timedelta(minutes=55)
        # landed ~75 min ago: T-55 to departure matches the spec scenario
        self.inbound_arrival = self.now - timedelta(minutes=75)
        self.total_bags = total_bags
        self.n_missing = missing_transfer_event
        self.n_incomplete = incomplete_sequence

    def bag_ref(self, i: int) -> str:
        return f"BAG-SYN-{i:06d}"

    def _event(
        self,
        idx: int,
        bag_ref: str | None,
        event_type: str,
        when: datetime,
        *,
        flight: str | None,
        source: str,
        station: str | None = None,
        location: str | None = None,
        attributes: dict | None = None,
    ) -> dict[str, Any]:
        return {
            "event_id": f"evt-{idx:05d}-{event_type.lower()}",
            "event_type": event_type,
            "schema_version": "1.0",
            "bag_reference": bag_ref,
            "journey_reference": f"JR-{hash(bag_ref or '') % 9000 + 1000}" if bag_ref else None,
            "flight_reference": flight,
            "station": station or self.station,
            "event_time": when.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "source": {"system": source, "event_id": f"{source}-{idx:05d}"},
            "location_reference": location,
            "confidence": "SOURCE_CONFIRMED",
            # replay: batch catch-up loads are exempt from delivery-lag flags
            "attributes": {"replay": True, **(attributes or {})},
        }

    def _origin_events(self, i: int) -> list[dict[str, Any]]:
        """BAG_ACCEPTED + BAG_LOADED at origin on the inbound flight —
        these establish the bag and its journey upstream."""
        bag = self.bag_ref(i)
        t = self.inbound_arrival - timedelta(minutes=self.rng.uniform(180, 300))
        events = []
        for j, (etype, loc, source) in enumerate(ORIGIN_CHAIN):
            events.append(self._event(
                i * 100 + 50 + j, bag, etype, t, flight=self.inbound_flight,
                source=source, station=self.origin_station, location=loc,
            ))
            t += timedelta(minutes=self.rng.uniform(20, 60))
        return events

    def _leg_flight(self, etype: str) -> str:
        """BAG_UNLOADED references the inbound leg (bag comes off the
        arriving aircraft); all later milestones reference the outbound."""
        return self.inbound_flight if etype == "BAG_UNLOADED" else self.outbound_flight

    def normal_bag_events(self, i: int) -> list[dict[str, Any]]:
        """Full milestone chain with realistic jitter. Timing is compressed:
        all events complete before `now` (later events arrive in flight
        updates / phase-2 postings, per spec §17 steps 8-11)."""
        bag = self.bag_ref(i)
        t = self.inbound_arrival + timedelta(minutes=self.rng.uniform(4, 15))
        events = self._origin_events(i)
        for j, (etype, loc, source) in enumerate(MILESTONE_CHAIN):
            events.append(self._event(
                i * 10 + j, bag, etype, t, flight=self._leg_flight(etype),
                source=source, location=loc,
            ))
            t += timedelta(minutes=self.rng.uniform(3, 8))
        return events

    def missing_transfer_bag_events(self, i: int) -> list[dict[str, Any]]:
        """Everything except BAG_TRANSFER_RECEIVED → forces OUT_OF_ORDER +
        a missing-transfer flag once the window passes."""
        bag = self.bag_ref(i)
        t = self.inbound_arrival + timedelta(minutes=self.rng.uniform(4, 15))
        events = self._origin_events(i)
        for j, (etype, loc, source) in enumerate(MILESTONE_CHAIN):
            if etype == "BAG_TRANSFER_RECEIVED":
                continue
            events.append(self._event(
                i * 10 + j, bag, etype, t, flight=self._leg_flight(etype),
                source=source, location=loc,
            ))
            t += timedelta(minutes=self.rng.uniform(5, 12))
        return events

    def incomplete_bag_events(self, i: int) -> list[dict[str, Any]]:
        """Variant anomalies for the 4 'incomplete sequence' bags."""
        bag = self.bag_ref(i)
        variant = i % 4
        t = self.inbound_arrival + timedelta(minutes=self.rng.uniform(4, 15))
        events = self._origin_events(i)
        if variant == 0:
            # only BAG_UNLOADED ever arrives — deep gap
            events.append(self._event(
                i * 10, bag, "BAG_UNLOADED", t, flight=self.inbound_flight,
                source="synthetic_bhs", location="ARRIVAL_RAMP",
            ))
        elif variant == 1:
            # contradiction: SORTED with an earlier event_time than DELIVERED
            for j, (etype, loc, source) in enumerate(MILESTONE_CHAIN[:3]):
                events.append(self._event(
                    i * 10 + j, bag, etype, t, flight=self._leg_flight(etype),
                    source=source, location=loc,
                ))
                t += timedelta(minutes=self.rng.uniform(5, 10))
            sorted_ev = self._event(
                i * 10 + 3, bag, "BAG_SORTED", self.inbound_arrival + timedelta(minutes=2),
                flight=self.outbound_flight, source="synthetic_bhs",
                location="SORTER_PIER_2",
            )
            events.append(sorted_ev)
        elif variant == 2:
            # duplicate delivery: same source_event_id sent twice upstream
            for j, (etype, loc, source) in enumerate(MILESTONE_CHAIN[:4]):
                events.append(self._event(
                    i * 10 + j, bag, etype, t, flight=self._leg_flight(etype),
                    source=source, location=loc,
                ))
                t += timedelta(minutes=self.rng.uniform(5, 10))
            events.append(dict(events[1]))  # exact duplicate redelivery
        else:
            # late-arriving event: event_time 8 min before ingestion
            for j, (etype, loc, source) in enumerate(MILESTONE_CHAIN[:3]):
                events.append(self._event(
                    i * 10 + j, bag, etype, t, flight=self._leg_flight(etype),
                    source=source, location=loc,
                ))
                t += timedelta(minutes=self.rng.uniform(5, 10))
            late = self._event(
                i * 10 + 3, bag, "BAG_SORTED", self.now - timedelta(minutes=8),
                flight=self.outbound_flight, source="synthetic_bhs",
                location="SORTER_PIER_2",
            )
            events.append(late)
        return events

    def flight_update_events(self, idx: int) -> list[dict[str, Any]]:
        """Delay update posted after the initial batch: ETD +10m exercises
        reassessment triggers."""
        new_etd = self.outbound_etd + timedelta(minutes=10)
        return [
            self._event(
                idx, None, "FLIGHT_DELAY_UPDATED", self.now,
                flight=self.outbound_flight, source="mock_flight_provider",
                attributes={"new_estimated_departure_at":
                            new_etd.astimezone(UTC).isoformat().replace("+00:00", "Z"),
                            "replay": False},
            )
        ]

    def initial_events(self) -> dict[str, list[dict[str, Any]]]:
        """Events available at sim start, grouped per source token."""
        normal = self.total_bags - self.n_missing - self.n_incomplete
        per_source: dict[str, list[dict[str, Any]]] = {
            "synthetic_brs": [], "synthetic_bhs": [], "mock_flight_provider": [],
        }
        for i in range(normal):
            for e in self.normal_bag_events(i):
                per_source[e["source"]["system"]].append(e)
        for i in range(normal, normal + self.n_missing):
            for e in self.missing_transfer_bag_events(i):
                per_source[e["source"]["system"]].append(e)
        for i in range(normal + self.n_missing, self.total_bags):
            for e in self.incomplete_bag_events(i):
                per_source[e["source"]["system"]].append(e)
        return per_source
