"""AC8, AC11: the service interface other modules use."""

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.errors import BusinessRuleError, NotFoundError, PermissionDeniedError
from app.modules.contacts import service
from app.modules.contacts.schemas import ContactCreate
from tests.contacts.conftest import ContactsWorld


async def _make(db: AsyncSession, ctx, **kw):  # type: ignore[no-untyped-def]
    return await service.create_contact(db, ctx, ContactCreate(type=kw.pop("type", "client"), **kw))


async def test_get_or_create_reuses_oldest_active_and_never_modifies(
    db_session: AsyncSession, world: ContactsWorld
) -> None:
    ctx = world.ctxs["owner"]
    old = await _make(db_session, ctx, name="Original", email="a@x.com", phone="111", notes="keep")
    newer = await _make(db_session, ctx, name="Newer", email="a@x.com", confirm_duplicate=True)
    summary, created = await service.get_or_create_by_email(
        db_session, ctx, email=" A@X.com ", name="Attacker", phone="999"
    )
    assert created is False
    assert summary.id == old.id
    assert summary.name == "Original"
    assert summary.phone == "111"
    after = await service.get_contact(db_session, ctx, old.id)
    assert after.name == "Original"
    assert after.phone == "111"
    assert after.notes == "keep"
    # Archived oldest is skipped: the next oldest active one matches.
    await service.archive_contact(db_session, ctx, old.id)
    summary, created = await service.get_or_create_by_email(
        db_session, ctx, email="a@x.com", name="N", phone=None
    )
    assert (summary.id, created) == (newer.id, False)


async def test_get_or_create_creates_client(db_session: AsyncSession, world: ContactsWorld) -> None:
    ctx = world.ctxs["field"]  # app.access is enough; the calling module checks its own perm
    summary, created = await service.get_or_create_by_email(
        db_session, ctx, email="New@Example.com", name="Newbie", phone="555-1234"
    )
    assert created is True
    assert (summary.type, summary.email, summary.display_name) == (
        "client",
        "new@example.com",
        "Newbie",
    )
    row = (
        await db_session.execute(
            text("SELECT created_by_user_id FROM contacts WHERE id = :i"), {"i": summary.id}
        )
    ).scalar_one()
    assert row == ctx.user_id


@pytest.mark.parametrize(
    "kw",
    [
        {"email": "bad", "name": "N", "phone": None},
        {"email": "ok@x.com", "name": "", "phone": None},
        {"email": "ok@x.com", "name": "n" * 121, "phone": None},
        {"email": "ok@x.com", "name": "N", "phone": "letters"},
    ],
)
async def test_get_or_create_rejects_bad_input_with_422(
    db_session: AsyncSession, world: ContactsWorld, kw: dict[str, str | None]
) -> None:
    with pytest.raises(BusinessRuleError):
        await service.get_or_create_by_email(db_session, world.ctxs["owner"], **kw)  # type: ignore[arg-type]


_NUL_INPUTS = [
    ({"email": "a\u0000@x.com", "name": "N", "phone": None}, "email"),
    ({"email": "ok@x.com", "name": "N\u0000", "phone": None}, "name"),
    ({"email": "ok@x.com", "name": "N", "phone": "555\u0000"}, "phone"),
    ({"email": "ok@x.com", "name": "N\ud800", "phone": None}, "name"),
    ({"email": "ok@x.com", "name": "N\u0007", "phone": None}, "name"),
]


@pytest.mark.parametrize(("kw", "field"), _NUL_INPUTS)
async def test_get_or_create_rejects_control_characters(
    db_session: AsyncSession, world: ContactsWorld, kw: dict[str, str | None], field: str
) -> None:
    """B1: field paths have no `body.` prefix (A3); nothing is written."""
    with pytest.raises(BusinessRuleError) as info:
        await service.get_or_create_by_email(db_session, world.ctxs["owner"], **kw)  # type: ignore[arg-type]
    details = info.value.details or []
    assert (field, "invalid_characters") in [(d.field, d.code) for d in details]
    with pytest.raises(BusinessRuleError):
        await service.create_linked_contact(
            db_session,
            world.ctxs["owner"],
            type="client",
            **kw,  # type: ignore[arg-type]
        )
    count = (
        await db_session.execute(
            text("SELECT count(*) FROM contacts WHERE organization_id = :o"), {"o": world.org_id}
        )
    ).scalar_one()
    assert count == 0


@pytest.mark.parametrize(("kw", "field"), _NUL_INPUTS)
async def test_system_get_or_create_rejects_control_characters(
    db_session: AsyncSession, world: ContactsWorld, kw: dict[str, str | None], field: str
) -> None:
    """B1: the public lead form path (S1-006) gets a 422, never a 500 from Postgres."""
    with pytest.raises(BusinessRuleError) as info:
        await service.system_get_or_create_by_email(
            db_session,
            organization_id=world.org_id,
            **kw,  # type: ignore[arg-type]
        )
    details = info.value.details or []
    assert (field, "invalid_characters") in [(d.field, d.code) for d in details]
    # The session is still usable (nothing reached Postgres and failed).
    assert (await db_session.execute(text("SELECT 1"))).scalar_one() == 1


async def test_search_contact_ids_rejects_control_characters(
    db_session: AsyncSession, world: ContactsWorld
) -> None:
    with pytest.raises(BusinessRuleError) as info:
        await service.search_contact_ids(db_session, world.ctxs["owner"], "a\u0000")
    assert [(d.field, d.code) for d in info.value.details or []] == [("q", "invalid_characters")]


async def test_system_get_or_create_unknown_or_deleted_org_is_not_found(
    db_session: AsyncSession, world: ContactsWorld, other_world: ContactsWorld
) -> None:
    """A2: an organization that doesn't exist (or is soft-deleted) is a NotFoundError, not an
    IntegrityError 500; nothing is written."""
    with pytest.raises(NotFoundError):
        await service.system_get_or_create_by_email(
            db_session, organization_id=uuid4(), email="n@x.com", name="N", phone=None
        )
    await db_session.execute(
        text("UPDATE organizations SET deleted_at = now() WHERE id = :o"),
        {"o": other_world.org_id},
    )
    with pytest.raises(NotFoundError):
        await service.system_get_or_create_by_email(
            db_session, organization_id=other_world.org_id, email="n@x.com", name="N", phone=None
        )
    count = (
        await db_session.execute(text("SELECT count(*) FROM contacts WHERE email = 'n@x.com'"))
    ).scalar_one()
    assert count == 0


async def test_system_get_or_create_is_org_scoped(
    db_session: AsyncSession, world: ContactsWorld, other_world: ContactsWorld
) -> None:
    mine = await _make(db_session, world.ctxs["owner"], name="Mine", email="s@x.com")
    summary, created = await service.system_get_or_create_by_email(
        db_session, organization_id=other_world.org_id, email="s@x.com", name="Theirs", phone=None
    )
    assert created is True
    assert summary.id != mine.id
    row = (
        await db_session.execute(
            text("SELECT organization_id, created_by_user_id FROM contacts WHERE id = :i"),
            {"i": summary.id},
        )
    ).one()
    assert row.organization_id == other_world.org_id
    assert row.created_by_user_id is None
    again, created2 = await service.system_get_or_create_by_email(
        db_session, organization_id=other_world.org_id, email="S@x.com", name="Other", phone=None
    )
    assert (again.id, created2) == (summary.id, False)


async def test_assert_contacts_linkable(
    db_session: AsyncSession, world: ContactsWorld, other_world: ContactsWorld
) -> None:
    ctx = world.ctxs["owner"]
    ok = await _make(db_session, ctx, name="Ok")
    gone = await _make(db_session, ctx, name="Gone")
    foreign = await _make(db_session, other_world.ctxs["owner"], name="Foreign")
    await service.assert_contacts_linkable(db_session, ctx, [])
    await service.assert_contacts_linkable(db_session, ctx, [ok.id, ok.id])
    with pytest.raises(NotFoundError):
        await service.assert_contacts_linkable(db_session, ctx, [ok.id, foreign.id])
    with pytest.raises(NotFoundError):
        await service.assert_contacts_linkable(db_session, ctx, [uuid4()])
    await service.archive_contact(db_session, ctx, gone.id)
    with pytest.raises(BusinessRuleError) as info:
        await service.assert_contacts_linkable(db_session, ctx, [ok.id, gone.id])
    assert info.value.code == "contact_archived"


async def test_search_contact_ids_includes_archived(
    db_session: AsyncSession, world: ContactsWorld, other_world: ContactsWorld
) -> None:
    ctx = world.ctxs["owner"]
    a = await _make(db_session, ctx, name="Findme One")
    b = await _make(db_session, ctx, name="Findme Two")
    await _make(db_session, ctx, name="Other")
    await _make(db_session, other_world.ctxs["owner"], name="Findme Foreign")
    await service.archive_contact(db_session, ctx, b.id)
    assert await service.search_contact_ids(db_session, ctx, "findme") == [a.id, b.id]
    assert await service.search_contact_ids(db_session, ctx, "  ") == []
    assert await service.search_contact_ids(db_session, ctx, "findme", limit=1) == [a.id]
    with pytest.raises(PermissionDeniedError):
        await service.search_contact_ids(db_session, world.ctxs["client"], "x")


async def test_create_linked_contact_no_duplicate_check(
    db_session: AsyncSession, world: ContactsWorld
) -> None:
    ctx = world.ctxs["owner"]
    one = await service.create_linked_contact(
        db_session, ctx, type="client", name="L", email="l@x.com", phone=None
    )
    two = await service.create_linked_contact(
        db_session, ctx, type="client", name="L2", email="l@x.com", phone=None
    )
    assert one.id != two.id


async def test_commit_false_leaves_nothing_after_rollback(
    db_session: AsyncSession, world: ContactsWorld
) -> None:
    ctx = world.ctxs["owner"]
    await db_session.commit()
    nested = await db_session.begin_nested()
    summary, _ = await service.get_or_create_by_email(
        db_session, ctx, email="rb@x.com", name="RB", phone=None, commit=False
    )
    linked = await service.create_linked_contact(
        db_session, ctx, type="sub", name="RB2", email=None, phone=None, commit=False
    )
    await nested.rollback()
    found = await service.get_contact_summaries(db_session, ctx, [summary.id, linked.id])
    assert found == {}


async def test_get_contact_summaries_field_allowed(
    db_session: AsyncSession, world: ContactsWorld, other_world: ContactsWorld
) -> None:
    owner = world.ctxs["owner"]
    live = await _make(db_session, owner, name="Live", phone="555-0000", notes="secret", trade=None)
    arch = await _make(db_session, owner, name="Arch", type="sub", trade="Roofing")
    await service.archive_contact(db_session, owner, arch.id)
    foreign = await _make(db_session, other_world.ctxs["owner"], name="Foreign")
    got = await service.get_contact_summaries(
        db_session, world.ctxs["field"], [live.id, arch.id, foreign.id]
    )
    assert set(got) == {live.id, arch.id}
    assert got[live.id].phone == "555-0000"
    assert got[arch.id].archived is True
    assert not hasattr(got[live.id], "notes")
    assert not hasattr(got[arch.id], "trade")
    assert await service.get_contact_summaries(db_session, owner, []) == {}


async def test_get_contact_summaries_limit(db_session: AsyncSession, world: ContactsWorld) -> None:
    with pytest.raises(BusinessRuleError):
        await service.get_contact_summaries(
            db_session, world.ctxs["owner"], [uuid4() for _ in range(501)]
        )


@pytest.mark.parametrize("role", ["client", "sub"])
async def test_get_contact_summaries_client_and_sub_denied(
    db_session: AsyncSession, world: ContactsWorld, role: str
) -> None:
    ctx = world.ctxs[role]
    for call in (
        service.get_contact_summaries(db_session, ctx, [uuid4()]),
        service.assert_contacts_linkable(db_session, ctx, [uuid4()]),
        service.create_linked_contact(
            db_session, ctx, type="client", name="n", email=None, phone=None
        ),
        service.get_or_create_by_email(db_session, ctx, email="a@x.com", name="n", phone=None),
    ):
        with pytest.raises(PermissionDeniedError):
            await call


async def test_get_or_create_concurrent_creates_one_contact(
    test_engine: AsyncEngine,
) -> None:
    """Two simultaneous public-form submissions for the same email create one contact."""
    org_id = uuid4()
    async with test_engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO organizations (id, name) VALUES (:i, 'Race Org')"), {"i": org_id}
        )

    async def call() -> tuple[UUID, bool]:
        async with AsyncSession(test_engine, expire_on_commit=False) as s:
            summary, created = await service.system_get_or_create_by_email(
                s, organization_id=org_id, email="race@x.com", name="Racer", phone=None
            )
            return summary.id, created

    try:
        results = await asyncio.gather(*(call() for _ in range(6)))
        assert len({r[0] for r in results}) == 1
        assert [r[1] for r in results].count(True) == 1
    finally:
        async with test_engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM contacts WHERE organization_id = :i"), {"i": org_id}
            )
            await conn.execute(text("DELETE FROM organizations WHERE id = :i"), {"i": org_id})
