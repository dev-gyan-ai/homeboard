"""UUIDv7 (RFC 9562) keys: time-ordered, so primary-key indexes stay append-friendly.

Replace with `uuid.uuid7()` when the project moves to Python 3.14.
"""

import os
import time
from uuid import UUID


def uuid7(timestamp_ms: int | None = None) -> UUID:
    """48-bit unix-ms timestamp, version 7, variant 10, 74 random bits."""
    ms = time.time_ns() // 1_000_000 if timestamp_ms is None else timestamp_ms
    rand = int.from_bytes(os.urandom(10), "big")  # 80 random bits, 74 are used
    rand_a = rand >> 68  # 12 bits
    rand_b = rand & ((1 << 62) - 1)  # 62 bits
    value = ((ms & ((1 << 48) - 1)) << 80) | (0x7 << 76) | (rand_a << 64) | (0b10 << 62) | rand_b
    return UUID(int=value)
