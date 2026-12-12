"""S1-001 AC10-AC12: the organization time zone (stored at creation, Owner-only change with an
audit row, backfill for existing organizations) and organization-local dates."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from sqlalchemy import create_engine, delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession
from sqlalchemy.pool import NullPool

from app.core.config import Settings
from app.core.errors import PermissionDeniedError
from app.core.localtime import DEFAULT_ORG_TIMEZONE
from app.core.permissions import Role
from app.core.tenancy import TenantContext
from app.modules.audit.models import AuditLog
from app.modules.auth.models import User
from app.modules.orgs import service
from app.modules.orgs.models import Membership, Organization, RolePermission
from app.modules.orgs.service import TimezoneInvalidError
from tests.factories import add_member, make_org, make_user, principal_of, tenant_context
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient

CREATE_URL = "/api/v1/organizations"
CURRENT_URL = "/api/v1/organizations/current"
TZ_URL = "/api/v1/organizations/current/timezone"


async def _stored_zone(db: AsyncSession, org_id: UUID) -> Any:
    settings = await db.scalar(select(Organization.settings).where(Organization.id == org_id))
    assert settings is not None
    return settings.get("timezone")


async def _audit_rows(db: AsyncSession, org_id: UUID) -> list[AuditLog]:
    return list(
        (
            await db.execute(
                select(AuditLog).where(
                    AuditLog.organization_id == org_id, AuditLog.action == "org.timezone_changed"
                )
            )
        ).scalars()
    )


# --- AC10: stored at creation -----------------------------------------------------------------


async def test_create_stores_browser_zone(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as c:
        response = await c.post(
            CREATE_URL, json={"name": "Chicago Co", "timezone": "America/Chicago"}
        )
        assert response.status_code == 201
        org_id = response.json()["id"]
        current = await c.get(CURRENT_URL, headers={"X-Organization-Id": org_id})
    assert await _stored_zone(db_session, UUID(org_id)) == "America/Chicago"
    assert current.json()["timezone"] == "America/Chicago"


@pytest.mark.parametrize(
    "zone",
    [
        None,
        "",
        "   ",
        "Not/AZone",
        "america/chicago",  # IANA names are case-sensitive
        "../../etc/passwd",
        "Factory",
        "posixrules",
        "x" * 10_000,
        "Amérique/Chicago",
        123,
        12.5,
        True,
        ["America/Chicago"],
        {"name": "America/Chicago"},
    ],
)
async def test_create_falls_back_to_default_zone(
    app: FastAPI, db_session: AsyncSession, settings: Settings, zone: Any
) -> None:
    """AC10: a missing, wrong-typed or unknown zone stores America/New_York; creation succeeds."""
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as c:
        response = await c.post(CREATE_URL, json={"name": "Fallback Co", "timezone": zone})
    assert response.status_code == 201, response.text
    assert await _stored_zone(db_session, UUID(response.json()["id"])) == DEFAULT_ORG_TIMEZONE


async def test_create_without_zone_field(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as c:
        response = await c.post(CREATE_URL, json={"name": "No Zone Co"})
    assert response.status_code == 201
    assert await _stored_zone(db_session, UUID(response.json()["id"])) == DEFAULT_ORG_TIMEZONE


async def test_create_audit_records_zone(db_session: AsyncSession, settings: Settings) -> None:
    user = await make_user(db_session, settings)
    org = await service.create_organization(
        db_session, principal_of(user), name="Audit Zone", timezone="Pacific/Auckland"
    )
    row = (
        await db_session.execute(
            select(AuditLog).where(
                AuditLog.organization_id == org.id, AuditLog.action == "org.created"
            )
        )
    ).scalar_one()
    assert row.metadata_["timezone"] == "Pacific/Auckland"


def test_backfill_migration_sets_default_only_where_missing(test_settings: Settings) -> None:
    """AC10: organizations that existed before S1-001 get America/New_York; a zone that is
    already set is kept; other settings keys survive. Runs the real migration step."""
    from alembic import command

    from tests.conftest import alembic_config

    cfg = alembic_config()
    engine = create_engine(test_settings.sync_database_url, poolclass=NullPool)
    ids = [uuid.uuid4() for _ in range(3)]
    try:
        command.downgrade(cfg, "a517af8c8781")  # just before the backfill
        with engine.begin() as conn:
            for org_id, settings_json in zip(
                ids,
                ["{}", '{"timezone": "America/Denver"}', '{"markup": "20"}'],
                strict=True,
            ):
                conn.execute(
                    text(
                        "INSERT INTO organizations (id, name, settings) "
                        "VALUES (:id, 'Old Co', CAST(:s AS jsonb))"
                    ),
                    {"id": org_id, "s": settings_json},
                )
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            rows = dict(
                conn.execute(
                    text("SELECT id, settings FROM organizations WHERE id = ANY(:ids)"),
                    {"ids": ids},
                ).all()
            )
        assert rows[ids[0]] == {"timezone": "America/New_York"}
        assert rows[ids[1]] == {"timezone": "America/Denver"}
        assert rows[ids[2]] == {"markup": "20", "timezone": "America/New_York"}
    finally:
        command.upgrade(cfg, "head")
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM organizations WHERE id = ANY(:ids)"), {"ids": ids})
        engine.dispose()


# --- AC11: Owner-only change ------------------------------------------------------------------


async def test_owner_changes_zone_and_it_is_audited(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    owner = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    async with await signed_in_client(app, db_session, owner.id, org_id=org.id) as c:
        response = await c.put(
            TZ_URL,
            json={"timezone": "America/Los_Angeles"},
            headers={"x-test-client-ip": "203.0.113.7", "User-Agent": "tz-test"},
        )
        current = await c.get(CURRENT_URL)
    assert response.status_code == 200, response.text
    assert response.json()["timezone"] == "America/Los_Angeles"
    assert response.json()["id"] == str(org.id)
    assert current.json()["timezone"] == "America/Los_Angeles"
    assert await _stored_zone(db_session, org.id) == "America/Los_Angeles"
    rows = await _audit_rows(db_session, org.id)
    assert len(rows) == 1
    assert rows[0].actor_user_id == owner.id
    assert rows[0].entity_type == "organization"
    assert rows[0].entity_id == org.id
    assert rows[0].metadata_ == {"from": "America/New_York", "to": "America/Los_Angeles"}
    assert rows[0].ip == "203.0.113.7"
    assert rows[0].user_agent == "tz-test"


async def test_same_zone_is_a_no_op_without_audit(
    db_session: AsyncSession, settings: Settings
) -> None:
    owner = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    ctx = await tenant_context(db_session, owner.id, org.id)
    out = await service.update_timezone(db_session, ctx, timezone=DEFAULT_ORG_TIMEZONE)
    assert out.timezone == DEFAULT_ORG_TIMEZONE
    assert await _audit_rows(db_session, org.id) == []


async def test_other_settings_keys_are_kept(db_session: AsyncSession, settings: Settings) -> None:
    owner = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    await db_session.execute(
        update(Organization)
        .where(Organization.id == org.id)
        .values(settings={"timezone": "America/New_York", "markup": "20"})
    )
    await db_session.commit()
    ctx = await tenant_context(db_session, owner.id, org.id)
    await service.update_timezone(db_session, ctx, timezone="Europe/London")
    stored = await db_session.scalar(select(Organization.settings).where(Organization.id == org.id))
    assert stored == {"timezone": "Europe/London", "markup": "20"}


@pytest.mark.parametrize(
    "body",
    [
        {"timezone": "Mars/Olympus"},
        {"timezone": ""},
        {"timezone": "america/new_york"},
        {"timezone": "x" * 10_000},
        {"timezone": "../../etc/passwd"},
        {"timezone": "Factory"},
        {"timezone": "Amérique/Paris"},
    ],
)
async def test_invalid_zone_is_a_field_error(
    app: FastAPI, db_session: AsyncSession, settings: Settings, body: dict[str, Any]
) -> None:
    owner = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    async with await signed_in_client(app, db_session, owner.id, org_id=org.id) as c:
        response = await c.put(TZ_URL, json=body)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"][0]["field"] == "body.timezone"
    assert error["details"][0]["code"] == "timezone_invalid"
    assert error["details"][0]["message"] == "Choose a time zone from the list."
    assert await _stored_zone(db_session, org.id) == DEFAULT_ORG_TIMEZONE
    assert await _audit_rows(db_session, org.id) == []


@pytest.mark.parametrize(
    "body", [{"timezone": 5}, {"timezone": None}, {"timezone": ["UTC"]}, {}, [], "UTC"]
)
async def test_wrong_types_are_422(
    app: FastAPI, db_session: AsyncSession, settings: Settings, body: Any
) -> None:
    owner = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    async with await signed_in_client(app, db_session, owner.id, org_id=org.id) as c:
        response = await c.put(TZ_URL, json=body)
    assert response.status_code == 422
    assert await _stored_zone(db_session, org.id) == DEFAULT_ORG_TIMEZONE


async def test_service_rejects_invalid_zone(db_session: AsyncSession, settings: Settings) -> None:
    """The service validates too (callers other than the router)."""
    owner = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    ctx = await tenant_context(db_session, owner.id, org.id)
    with pytest.raises(TimezoneInvalidError) as exc:
        await service.update_timezone(db_session, ctx, timezone="Nowhere/Land")
    assert exc.value.status_code == 422
    assert exc.value.details is not None
    assert exc.value.details[0].field == "body.timezone"


@pytest.mark.parametrize(
    "role", [Role.PROJECT_MANAGER, Role.OFFICE, Role.FIELD, Role.CLIENT, Role.SUB]
)
async def test_non_owner_roles_get_403_but_can_read(
    app: FastAPI, db_session: AsyncSession, settings: Settings, role: Role
) -> None:
    owner = await make_user(db_session, settings)
    member = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    await add_member(db_session, org.id, member, role)
    async with await signed_in_client(app, db_session, member.id, org_id=org.id) as c:
        response = await c.put(TZ_URL, json={"timezone": "America/Chicago"})
        current = await c.get(CURRENT_URL)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"
    assert current.status_code == 200
    assert current.json()["timezone"] == DEFAULT_ORG_TIMEZONE
    assert await _stored_zone(db_session, org.id) == DEFAULT_ORG_TIMEZONE
    assert await _audit_rows(db_session, org.id) == []

    ctx = await tenant_context(db_session, member.id, org.id)
    with pytest.raises(PermissionDeniedError):  # the service checks too
        await service.update_timezone(db_session, ctx, timezone="America/Chicago")


async def test_another_orgs_zone_cannot_be_read_or_changed(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    owner_a = await make_user(db_session, settings)
    owner_b = await make_user(db_session, settings)
    org_a = await make_org(db_session, owner_a, name="A")
    org_b = await make_org(db_session, owner_b, name="B")
    async with await signed_in_client(app, db_session, owner_a.id, org_id=org_b.id) as c:
        changed = await c.put(TZ_URL, json={"timezone": "Asia/Tokyo"})
        read = await c.get(CURRENT_URL)
    assert changed.status_code == 404
    assert read.status_code == 404
    assert await _stored_zone(db_session, org_b.id) == DEFAULT_ORG_TIMEZONE
    assert await _audit_rows(db_session, org_b.id) == []
    assert await _audit_rows(db_session, org_a.id) == []


async def test_anonymous_401(client: ApiClient) -> None:
    response = await client.put(
        TZ_URL,
        json={"timezone": "America/Chicago"},
        headers={"X-Organization-Id": str(uuid.uuid4())},
    )
    assert response.status_code == 401


async def test_change_requires_csrf(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    owner = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    async with await signed_in_client(app, db_session, owner.id, org_id=org.id) as c:
        c.auto_csrf = False
        response = await c.put(TZ_URL, json={"timezone": "America/Chicago"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


# --- Concurrency: two Owners change the zone at once ------------------------------------------


@pytest.fixture
async def committed_two_owner_org(
    test_engine: AsyncEngine, test_settings: Settings
) -> AsyncIterator[tuple[UUID, list[UUID]]]:
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        first = await make_user(db, test_settings)
        second = await make_user(db, test_settings)
        org = await make_org(db, first)
        await add_member(db, org.id, second, Role.OWNER)
    try:
        yield org.id, [first.id, second.id]
    finally:
        async with AsyncSession(test_engine) as db:
            await db.execute(delete(AuditLog).where(AuditLog.organization_id == org.id))
            await db.execute(delete(RolePermission).where(RolePermission.organization_id == org.id))
            await db.execute(delete(Membership).where(Membership.organization_id == org.id))
            await db.execute(delete(Organization).where(Organization.id == org.id))
            await db.execute(delete(User).where(User.id.in_([first.id, second.id])))
            await db.commit()


async def test_concurrent_changes_serialize_and_audit_the_true_previous_zone(
    test_engine: AsyncEngine, committed_two_owner_org: tuple[UUID, list[UUID]]
) -> None:
    """The row lock serializes the two changes: the audit trail is a chain (from -> to) that
    starts at the old zone and ends at the stored zone, with no lost update.

    The chain is rebuilt from the rows' from/to metadata, not from `created_at`: that column is
    the transaction start time, and the second writer's transaction starts before it waits on
    the row lock, so the timestamps can come out in either order."""
    org_id, owners = committed_two_owner_org

    async def change(actor: UUID, zone_name: str) -> None:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = await tenant_context(db, actor, org_id)
            await db.commit()  # end the read transaction before the locked one starts
            await service.update_timezone(db, ctx, timezone=zone_name)

    await asyncio.gather(change(owners[0], "Asia/Tokyo"), change(owners[1], "Europe/Paris"))
    async with AsyncSession(test_engine) as db:
        stored = await _stored_zone(db, org_id)
        rows = await _audit_rows(db, org_id)
        count = await db.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.organization_id == org_id, AuditLog.action == "org.timezone_changed")
        )
    assert count == 2
    entries = [r.metadata_ for r in rows]
    # Exactly one change starts from the original zone; a lost update (both writers reading
    # New York) would give two.
    starts = [e for e in entries if e["from"] == "America/New_York"]
    assert len(starts) == 1, entries
    first = starts[0]
    (second,) = [e for e in entries if e is not first]
    assert second["from"] == first["to"]
    assert second["to"] == stored
    assert {first["to"], second["to"]} == {"Asia/Tokyo", "Europe/Paris"}


# --- AC12: the service interface for "today" --------------------------------------------------


async def _org_in_zone(
    db: AsyncSession, settings: Settings, zone_name: str
) -> tuple[TenantContext, UUID]:
    owner = await make_user(db, settings)
    org = await service.create_organization(
        db, principal_of(owner), name=zone_name, timezone=zone_name
    )
    return await tenant_context(db, owner.id, org.id), org.id


async def test_same_instant_gives_different_local_dates(
    db_session: AsyncSession, settings: Settings
) -> None:
    """AC12: 2026-12-12T06:00Z is still the 11th in Los Angeles but already the 12th in
    Auckland (and in New York it is the 12th at 01:00)."""
    now = datetime(2026, 12, 12, 6, 0, tzinfo=UTC)
    la, _ = await _org_in_zone(db_session, settings, "America/Los_Angeles")
    akl, _ = await _org_in_zone(db_session, settings, "Pacific/Auckland")
    assert await service.org_today(db_session, la, now=now) == date(2026, 12, 11)
    assert await service.org_today(db_session, akl, now=now) == date(2026, 12, 12)
    assert await service.get_org_timezone(db_session, la) == ZoneInfo("America/Los_Angeles")


async def test_org_today_across_utc_midnight(db_session: AsyncSession, settings: Settings) -> None:
    ny, _ = await _org_in_zone(db_session, settings, "America/New_York")
    before = datetime(2026, 12, 13, 4, 59, tzinfo=UTC)  # 23:59 on the 12th in New York
    after = datetime(2026, 12, 13, 5, 0, tzinfo=UTC)  # 00:00 on the 13th
    assert await service.org_today(db_session, ny, now=before) == date(2026, 12, 12)
    assert await service.org_today(db_session, ny, now=after) == date(2026, 12, 13)


async def test_org_today_defaults_to_now(db_session: AsyncSession, settings: Settings) -> None:
    ctx, _ = await _org_in_zone(db_session, settings, "UTC")
    assert await service.org_today(db_session, ctx) == datetime.now(UTC).date()


@pytest.mark.parametrize("stored", [{}, {"timezone": "Gone/Zone"}, {"timezone": 7}])
async def test_missing_or_unknown_stored_zone_falls_back(
    db_session: AsyncSession, settings: Settings, stored: dict[str, Any]
) -> None:
    ctx, org_id = await _org_in_zone(db_session, settings, "Asia/Tokyo")
    await db_session.execute(
        update(Organization).where(Organization.id == org_id).values(settings=stored)
    )
    await db_session.commit()
    assert await service.get_org_timezone(db_session, ctx) == ZoneInfo(DEFAULT_ORG_TIMEZONE)
    current = await service.get_current_organization(db_session, ctx)
    assert current.timezone == DEFAULT_ORG_TIMEZONE


async def test_portal_members_can_read_zone_but_need_membership(
    db_session: AsyncSession, settings: Settings
) -> None:
    ctx, org_id = await _org_in_zone(db_session, settings, "America/Denver")
    client_user = await make_user(db_session, settings)
    await add_member(db_session, org_id, client_user, Role.CLIENT)
    client_ctx = await tenant_context(db_session, client_user.id, org_id)
    assert await service.get_org_timezone(db_session, client_ctx) == ZoneInfo("America/Denver")
    assert ctx.organization_id == org_id
