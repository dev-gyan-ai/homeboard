"""S0-008 AC10: audit rows for social sign-up, sign-in, linking and failures (no PII, no
tokens in metadata)."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.modules.audit.models import AuditLog
from app.modules.auth.models import User
from tests.auth.oidc.fake_provider import FakeProvider, callback, sign_in_flow, start
from tests.factories import make_user
from tests.helpers.client import ApiClient, ip


async def _rows(db: AsyncSession, action: str) -> list[AuditLog]:
    stmt = select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.created_at)
    return list((await db.execute(stmt)).scalars())


async def test_social_sign_up_and_sign_in_are_audited(
    client: ApiClient, provider: FakeProvider, db_session: AsyncSession
) -> None:
    client.headers.update(ip("203.0.113.9"))
    await sign_in_flow(client, provider, sub="audit-sub", email="audit@example.com")
    await sign_in_flow(client, provider, sub="audit-sub", email="audit@example.com")
    user = (
        await db_session.execute(select(User).where(User.email == "audit@example.com"))
    ).scalar_one()

    [sign_up] = await _rows(db_session, "auth.sign_up")
    assert sign_up.actor_user_id == user.id
    assert sign_up.metadata_ == {"method": "google"}
    sign_ins = await _rows(db_session, "auth.sign_in.succeeded")
    assert [(r.actor_user_id, r.metadata_) for r in sign_ins] == [
        (user.id, {"method": "google"}),
        (user.id, {"method": "google"}),
    ]
    assert all(r.ip == "203.0.113.9" for r in sign_ins)
    assert all(r.organization_id is None for r in sign_ins)


async def test_verified_email_link_is_audited(
    client: ApiClient, provider: FakeProvider, db_session: AsyncSession, settings: Settings
) -> None:
    existing = await make_user(db_session, settings, email="linkaudit@example.com")
    await sign_in_flow(client, provider, sub="la-sub", email="linkaudit@example.com")
    [linked] = await _rows(db_session, "auth.identity_linked")
    assert linked.actor_user_id == existing.id
    assert linked.entity_type == "auth_identity"
    assert linked.metadata_ == {"provider": "google", "via": "verified_email"}


async def test_failures_are_audited_without_secrets(
    client: ApiClient, provider: FakeProvider, db_session: AsyncSession
) -> None:
    started = await start(client)
    params = provider.authorize(started.headers["location"], email="fail@example.com")
    provider.claim_overrides = {"aud": "other"}
    await callback(client, params)
    [failed] = await _rows(db_session, "auth.sign_in.failed")
    assert failed.metadata_ == {"method": "google", "reason": "token_audience"}
    blob = repr(failed.metadata_) + str(failed.user_agent)
    for secret in (params["code"], params["state"], "fail@example.com"):
        assert secret not in blob
