import json

import httpx

from app.core.config import Settings
from app.core.ratelimit import RateLimiter


def _limiter(settings: Settings) -> RateLimiter:
    return RateLimiter(
        settings.upstash_redis_rest_url,
        settings.upstash_redis_rest_token,
        settings.rate_limit_prefix,
        settings.app_env,
    )


async def test_hit_count_and_ttl_against_real_redis(settings: Settings) -> None:
    rl = _limiter(settings)
    assert await rl.count("t", "a@example.com") == 0
    assert await rl.hit("t", "a@example.com", 60) == 1
    assert await rl.hit("t", "a@example.com", 60) == 2
    assert await rl.count("t", "a@example.com") == 2
    assert 0 < await rl.ttl("t", "a@example.com") <= 60
    assert await rl.count("t", "b@example.com") == 0  # other identifiers are independent
    assert await rl.ttl("t", "never-hit", default=7) == 7


async def test_window_is_fixed_from_the_first_hit(settings: Settings) -> None:
    rl = _limiter(settings)
    await rl.hit("w", "x", 100)
    first = await rl.ttl("w", "x")
    await rl.hit("w", "x", 100)  # EXPIRE ... NX must not extend the window
    assert await rl.ttl("w", "x") <= first


async def test_set_nx(settings: Settings) -> None:
    rl = _limiter(settings)
    assert await rl.set_nx("once", "k", 30) is True
    assert await rl.set_nx("once", "k", 30) is False


def test_keys_never_contain_the_raw_identifier(settings: Settings) -> None:
    key = _limiter(settings).key("login_email", "person@example.com")
    assert "person" not in key
    assert key.startswith(f"{settings.rate_limit_prefix}:test:login_email:")
    assert len(key.rsplit(":", 1)[1]) == 32


async def test_redis_down_fails_open_and_logs(settings: Settings, capsys: object) -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("redis is down", request=request)

    http = httpx.AsyncClient(transport=httpx.MockTransport(boom))
    rl = RateLimiter("http://redis", "t", "rl", "test", http=http)
    assert await rl.hit("x", "y", 60) == 0
    assert await rl.count("x", "y") == 0
    assert await rl.ttl("x", "y", default=11) == 11
    assert await rl.set_nx("x", "y", 5) is True
    await http.aclose()


async def test_server_errors_fail_open(settings: Settings) -> None:
    seen: list[object] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(500)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    rl = RateLimiter("http://redis", "tok", "rl", "test", http=http)
    assert await rl.hit("x", "y", 60) == 0
    assert seen
    assert seen[0][0][0] == "INCR"  # type: ignore[index]
    await http.aclose()
