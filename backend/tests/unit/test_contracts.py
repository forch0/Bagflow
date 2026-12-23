"""Canonical envelope validation (doc 03 §5, spec 19 unit tests)."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from bagflow.contracts.events import EventEnvelope


def _base(**over):
    e = {
        "event_id": "e1",
        "event_type": "BAG_TRANSFER_RECEIVED",
        "schema_version": "1.0",
        "bag_reference": "BAG-1",
        "flight_reference": "BA081",
        "station": "LHR",
        "event_time": datetime.now(UTC).isoformat(),
        "source": {"system": "synthetic_brs", "event_id": "s1"},
        "confidence": "SOURCE_CONFIRMED",
        "attributes": {},
    }
    e.update(over)
    return e


def test_valid_bag_event():
    env = EventEnvelope.model_validate(_base())
    assert env.station == "LHR"
    assert env.required_reference_missing() is False


def test_station_normalised_upper():
    env = EventEnvelope.model_validate(_base(station="lhr"))
    assert env.station == "LHR"


def test_bag_event_requires_bag_reference():
    env = EventEnvelope.model_validate(_base(bag_reference=None))
    assert env.required_reference_missing() is True


def test_flight_event_requires_flight_reference():
    env = EventEnvelope.model_validate(
        _base(event_type="FLIGHT_DELAY_UPDATED", bag_reference=None, flight_reference=None)
    )
    assert env.required_reference_missing() is True


def test_unknown_event_type_rejected():
    with pytest.raises(ValidationError):
        EventEnvelope.model_validate(_base(event_type="BAG_TELEPORTED"))


def test_naive_event_time_rejected():
    with pytest.raises(ValidationError):
        EventEnvelope.model_validate(_base(event_time="2026-12-22T18:41:00"))


def test_extra_fields_rejected():
    with pytest.raises(ValidationError):
        EventEnvelope.model_validate(_base(unexpected="nope"))
