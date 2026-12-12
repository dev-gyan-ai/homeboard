"""AC1, AC2, AC3 (seeding) and AC8: creating an organization."""

from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.permissions import DEFAULT_ROLE_PERMISSIONS
from app.modules.audit.models import AuditLog
from app.modules.orgs import service
from app.modules.orgs.models import Membership, Organization, RolePermission
from app.modules.orgs.schemas import CreateOrganizationRequest
from tests.factories import make_user, principal_of
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient, ip

URL = "/api/v1/organizations"


async def _count(db: AsyncSession, model: Any) -> int:
    return int((await db.execute(select(func.count()).select_from(model))).scalar_one())


async def test_create_org_makes_owner(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as c:
        assert (await c.get("/api/v1/auth/me")).json()["memberships"] == []
        response = await c.post(URL, json={"name": "  Acme Builders  "})
        assert response.status_code == 201
        body = response.json()
        assert body["name"] == "Acme Builders"
        assert body["role"] == "owner"
        me = (await c.get("/api/v1/auth/me")).json()
    assert me["memberships"] == [
        {"organization_id": body["id"], "organization_name": "Acme Builders", "role": "owner"}
    ]
    assert me["default_organization_id"] == body["id"]
    org = (
        await db_session.execute(select(Organization).where(Organization.id == body["id"]))
    ).scalar_one()
    assert org.settings == {"timezone": "America/New_York"}  # S1-001 AC10: no zone sent
    assert org.deleted_at is None
    member = (
        await db_session.execute(select(Membership).where(Membership.organization_id == org.id))
    ).scalar_one()
    assert member.user_id == user.id
    assert member.role == "owner"
    assert member.last_active_at is not None


async def test_create_org_accepts_name_only(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    assert set(CreateOrganizationRequest.model_fields) == {"name", "timezone"}
    user = await make_user(db_session, settings)
    extra = {
        "name": "Name Only Co",
        "trade_type": "roofing",
        "logo": "x.png",
        "markup": "20",
        "tax_rate": "8.25",
        "settings": {"markup": "20"},
    }
    async with await signed_in_client(app, db_session, user.id) as c:
        response = await c.post(URL, json=extra)
    assert response.status_code == 201
    org = (
        await db_session.execute(
            select(Organization).where(Organization.id == response.json()["id"])
        )
    ).scalar_one()
    assert org.settings == {"timezone": "America/New_York"}  # unknown fields ignored


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("", "org_name_required"),
        ("   ", "org_name_required"),
        ("x" * 121, "org_name_too_long"),
        ("bad\x00name", "org_name_invalid"),
        ("tab\tname", "org_name_invalid"),
    ],
)
async def test_name_validation(
    app: FastAPI, db_session: AsyncSession, settings: Settings, name: str, code: str
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as c:
        response = await c.post(URL, json={"name": name})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"][0]["field"] == "body.name"
    assert error["details"][0]["code"] == code
    assert await _count(db_session, Organization) == 0


async def test_name_validation_messages(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as c:
        empty = await c.post(URL, json={"name": ""})
        long = await c.post(URL, json={"name": "x" * 121})
    assert empty.json()["error"]["details"][0]["message"] == "Company name is required."
    assert (
        long.json()["error"]["details"][0]["message"]
        == "Company name must be 120 characters or fewer."
    )


@pytest.mark.parametrize("body", [{"name": 123}, {"name": None}, {}, {"name": ["a"]}, []])
async def test_wrong_types_are_422(
    app: FastAPI, db_session: AsyncSession, settings: Settings, body: Any
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as c:
        response = await c.post(URL, json=body)
    assert response.status_code == 422


@pytest.mark.parametrize("name", ["x" * 120, "é" * 120, "Ünïcödé Builders 建筑"])
async def test_name_at_limit_and_unicode_ok(
    app: FastAPI, db_session: AsyncSession, settings: Settings, name: str
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as c:
        response = await c.post(URL, json={"name": name})
    assert response.status_code == 201
    assert response.json()["name"] == name


async def test_duplicate_names_allowed(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    first = await make_user(db_session, settings)
    second = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, first.id) as c:
        a = await c.post(URL, json={"name": "Same Name"})
        b = await c.post(URL, json={"name": "Same Name"})
    async with await signed_in_client(app, db_session, second.id) as c:
        other = await c.post(URL, json={"name": "Same Name"})
    assert {a.status_code, b.status_code, other.status_code} == {201}
    assert len({a.json()["id"], b.json()["id"], other.json()["id"]}) == 3


async def test_create_requires_sign_in(client: ApiClient) -> None:
    response = await client.post(URL, json={"name": "Acme"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


async def test_create_requires_csrf(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as c:
        c.auto_csrf = False
        response = await c.post(URL, json={"name": "Acme"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


async def test_role_permissions_seeded(db_session: AsyncSession, settings: Settings) -> None:
    user = await make_user(db_session, settings)
    org = await service.create_organization(db_session, principal_of(user), name="Seeded")
    rows = (
        await db_session.execute(
            select(RolePermission.role, RolePermission.permission).where(
                RolePermission.organization_id == org.id
            )
        )
    ).all()
    expected = {
        (role.value, perm.value)
        for role, perms in DEFAULT_ROLE_PERMISSIONS.items()
        for perm in perms
    }
    assert {(r.role, r.permission) for r in rows} == expected
    assert len(rows) == len(expected)


async def test_audit_written(app: FastAPI, db_session: AsyncSession, settings: Settings) -> None:
    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as c:
        response = await c.post(
            URL, json={"name": "Audited"}, headers={**ip("203.0.113.9"), "User-Agent": "ua-test"}
        )
    org_id = response.json()["id"]
    row = (
        await db_session.execute(select(AuditLog).where(AuditLog.action == "org.created"))
    ).scalar_one()
    assert str(row.organization_id) == org_id
    assert str(row.entity_id) == org_id
    assert row.entity_type == "organization"
    assert row.actor_user_id == user.id
    assert row.ip == "203.0.113.9"
    assert row.user_agent == "ua-test"
    assert "membership_id" in row.metadata_


async def test_atomic_on_failure(
    app: FastAPI,
    db_session: AsyncSession,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failure at the last step (the audit write) leaves no organization, membership or
    permission rows, through the service and through the route."""
    from app.modules.audit import service as audit_service

    async def _boom(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("forced failure")

    user = await make_user(db_session, settings)
    monkeypatch.setattr(audit_service, "record", _boom)

    with pytest.raises(RuntimeError):
        await service.create_organization(db_session, principal_of(user), name="Doomed")
    for model in (Organization, Membership, RolePermission):
        assert await _count(db_session, model) == 0, model

    async with await signed_in_client(app, db_session, user.id) as c:
        response = await c.post(URL, json={"name": "Doomed Too"})
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    for model in (Organization, Membership, RolePermission):
        assert await _count(db_session, model) == 0, model


async def test_role_permissions_role_check_constraint(
    db_session: AsyncSession, settings: Settings
) -> None:
    """S0-007 A5: an unknown role is rejected by `ck_role_permissions_role`, like memberships."""
    user = await make_user(db_session, settings)
    org = await service.create_organization(db_session, principal_of(user), name="Checked")
    savepoint = await db_session.begin_nested()
    db_session.add(RolePermission(organization_id=org.id, role="ownr", permission="app.access"))
    with pytest.raises(IntegrityError, match="ck_role_permissions_role"):
        await db_session.flush()
    await savepoint.rollback()
