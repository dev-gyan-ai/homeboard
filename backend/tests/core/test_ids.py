import time
from uuid import UUID

from app.core.ids import uuid7


def test_uuid7_version_and_variant() -> None:
    value = uuid7()
    assert isinstance(value, UUID)
    assert value.version == 7
    assert value.variant == "specified in RFC 4122"  # the RFC 9562 variant bits (10xx)
    assert (value.int >> 62) & 0b11 == 0b10


def test_uuid7_embeds_the_millisecond_timestamp() -> None:
    before = time.time_ns() // 1_000_000
    value = uuid7()
    after = time.time_ns() // 1_000_000
    assert before <= value.int >> 80 <= after
    assert uuid7(timestamp_ms=1_700_000_000_000).int >> 80 == 1_700_000_000_000


def test_uuid7_sorts_by_time_across_milliseconds() -> None:
    ids = [uuid7(timestamp_ms=1_700_000_000_000 + n) for n in range(50)]
    assert ids == sorted(ids)
    assert len(set(ids)) == 50


def test_uuid7_is_unique_within_one_millisecond() -> None:
    ids = {uuid7(timestamp_ms=1_700_000_000_000) for _ in range(1000)}
    assert len(ids) == 1000
