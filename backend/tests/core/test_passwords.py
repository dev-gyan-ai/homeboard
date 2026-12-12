import time

import pytest

from app.core.config import Settings
from app.core.security import (
    dummy_verify,
    hash_password,
    needs_rehash,
    verify_password,
)

PASSWORD = "correct-horse-battery"  # noqa: S105


def _with(settings: Settings, **update: int) -> Settings:
    return settings.model_copy(update=update)


async def test_hash_and_verify(settings: Settings) -> None:
    hashed = await hash_password(settings, PASSWORD)
    assert await verify_password(settings, hashed, PASSWORD) is True
    assert await verify_password(settings, hashed, PASSWORD + "x") is False
    assert PASSWORD not in hashed


async def test_verify_rejects_garbage_hash(settings: Settings) -> None:
    assert await verify_password(settings, "not-a-hash", PASSWORD) is False


async def test_hashes_are_salted(settings: Settings) -> None:
    assert await hash_password(settings, PASSWORD) != await hash_password(settings, PASSWORD)


def test_argon2id_default_params(settings: Settings) -> None:
    """AC13: the production defaults (Settings field defaults) are m=64 MiB, t=3, p=1."""
    fields = Settings.model_fields
    assert fields["argon2_time_cost"].default == 3
    assert fields["argon2_memory_kib"].default == 65536
    assert fields["argon2_parallelism"].default == 1


async def test_production_defaults_produce_expected_hash_prefix(settings: Settings) -> None:
    production = _with(settings, argon2_time_cost=3, argon2_memory_kib=65536, argon2_parallelism=1)
    hashed = await hash_password(production, PASSWORD)
    assert hashed.startswith("$argon2id$v=19$m=65536,t=3,p=1$")


async def test_rehash_when_params_change(settings: Settings) -> None:
    hashed = await hash_password(settings, PASSWORD)
    assert needs_rehash(settings, hashed) is False
    stronger = _with(settings, argon2_time_cost=settings.argon2_time_cost + 1)
    assert needs_rehash(stronger, hashed) is True
    bigger = _with(settings, argon2_memory_kib=settings.argon2_memory_kib * 2)
    assert needs_rehash(bigger, hashed) is True


async def test_dummy_verify_does_real_work(settings: Settings) -> None:
    """An unknown email must cost about as much as a wrong password (no timing oracle)."""
    costly = _with(settings, argon2_time_cost=2, argon2_memory_kib=32768)
    await dummy_verify(costly, "warm-up")  # computes and caches the dummy hash
    real = await hash_password(costly, PASSWORD)

    start = time.perf_counter()
    await verify_password(costly, real, "wrong-password")
    wrong = time.perf_counter() - start
    start = time.perf_counter()
    await dummy_verify(costly, "wrong-password")
    dummy = time.perf_counter() - start

    assert dummy > wrong * 0.5
    assert dummy < wrong * 2 + 0.05


@pytest.mark.parametrize("password", ["", " ", "pässwörd-ünïcode-✓"])
async def test_odd_passwords_round_trip(settings: Settings, password: str) -> None:
    hashed = await hash_password(settings, password)
    assert await verify_password(settings, hashed, password) is True
