"""Safety guard: tests must never run against a non-test database."""

from urllib.parse import urlsplit


def assert_test_database(url: str | None) -> str:
    """Return the URL if its database name ends with `_test`, otherwise raise ValueError."""
    if not url:
        raise ValueError("TEST_DATABASE_URL is not set")
    name = urlsplit(url).path.lstrip("/")
    if not name.endswith("_test"):
        raise ValueError(f"refusing to run tests against database {name!r} (must end with _test)")
    return url
