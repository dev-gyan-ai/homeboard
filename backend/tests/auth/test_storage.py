import hashlib
import hmac

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.security import derive_key, token_hash
from app.modules.auth.models import AuthToken, PasswordCredential, RefreshToken
from tests.auth.helpers import SIGN_UP_BODY, token_from
from tests.helpers.client import ApiClient
from tests.helpers.memory_email import MemoryEmailSender


async def test_secrets_stored_hashed(
    client: ApiClient, db_session: AsyncSession, settings: Settings, outbox: MemoryEmailSender
) -> None:
    password = SIGN_UP_BODY["password"]
    await client.post("/api/v1/auth/sign-up", json=SIGN_UP_BODY)
    refresh = client.cookie("refresh_token")
    access = client.cookie("access_token")
    emailed = token_from(outbox.outbox[0])
    assert refresh
    assert access

    credential = (await db_session.execute(select(PasswordCredential))).scalars().one()
    assert credential.password_hash.startswith("$argon2id$")
    assert password not in credential.password_hash

    expected = lambda value: hmac.new(  # noqa: E731
        derive_key(settings, "token-hash"), value.encode(), hashlib.sha256
    ).digest()
    stored_refresh = (await db_session.execute(select(RefreshToken))).scalars().one()
    assert stored_refresh.token_hash == expected(refresh) == token_hash(settings, refresh)
    assert stored_refresh.token_hash != refresh.encode()
    stored_link = (await db_session.execute(select(AuthToken))).scalars().one()
    assert stored_link.token_hash == expected(emailed)
    assert stored_link.token_hash != emailed.encode()

    # nothing sensitive in plain text anywhere in the auth tables, the audit log included
    dump = ""
    for table in (
        "users",
        "password_credentials",
        "auth_sessions",
        "refresh_tokens",
        "auth_tokens",
        "audit_log",
    ):
        rows = (await db_session.execute(text(f"SELECT t::text FROM {table} t"))).scalars().all()  # noqa: S608
        dump += "\n".join(rows)
    for secret in (password, refresh, access, emailed):
        assert secret not in dump
