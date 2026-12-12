# Fixtures live with the fake provider; importing them here registers them for this package.
from tests.auth.oidc.fake_provider import (  # noqa: F401
    _clear_oidc_cache,
    ec_key,
    other_rsa_key,
    provider,
    rsa_key,
    settings,
)
