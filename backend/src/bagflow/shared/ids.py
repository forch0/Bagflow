"""UUIDv7 primary-key generation (ADR-007: time-ordered, non-enumerable)."""

import os
import time
import uuid

_last_ms: int = 0
_counter: int = 0


def uuid7() -> uuid.UUID:
    """Generate a UUIDv7 (RFC 9562): 48-bit ms timestamp + random/counter bits."""
    global _last_ms, _counter
    ms = int(time.time() * 1000)
    if ms == _last_ms:
        _counter = (_counter + 1) & 0xFFF
        if _counter == 0:  # counter rolled over within the same millisecond
            while ms <= _last_ms:
                ms = int(time.time() * 1000)
    else:
        _counter = int.from_bytes(os.urandom(2), "big") & 0xFFF
    _last_ms = ms

    rand_b = int.from_bytes(os.urandom(8), "big") & 0x3FFFFFFFFFFFFFFF  # 62 random bits
    value = (
        (ms & 0xFFFFFFFFFFFF) << 80  # 48-bit unix ms timestamp
        | (0x7 << 76)  # version 7
        | (_counter << 64)  # 12-bit monotonic counter (rand_a)
        | (0x2 << 62)  # variant 10
        | rand_b
    )
    return uuid.UUID(int=value)


def new_id() -> uuid.UUID:
    return uuid7()
