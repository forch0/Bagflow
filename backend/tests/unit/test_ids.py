"""UUIDv7 ordering and validity."""

from bagflow.shared.ids import uuid7


def test_uuid7_version_and_variant():
    u = uuid7()
    assert u.version == 7
    assert u.variant == "specified in RFC 4122"


def test_uuid7_time_ordered():
    ids = [uuid7() for _ in range(500)]
    assert sorted(ids) == ids  # monotonically increasing
