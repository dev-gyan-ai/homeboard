"""S1-007: the builder's lead form settings (AC1, AC3, AC4, AC7, AC8)."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.modules.audit.models import AuditLog
from app.modules.leads.lead_forms import service as form_service
from app.modules.leads.lead_forms.models import LeadForm
from tests.factories import make_org, make_user
from tests.leads.leadkit import client_for, new_org
from tests.leads.public_form.formkit import (
    UNAVAILABLE,
    anonymous,
    body,
    counts,
    form_url,
    from_ip,
    submit_url,
)

FORMS = "/api/v1/lead-forms"


@pytest.fixture
async def visitor(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with anonymous(app) as c:
        yield c


async def _audit(db: AsyncSession, org_id: object) -> list[AuditLog]:
    rows = await db.execute(
        select(AuditLog)
        .where(AuditLog.organization_id == org_id, AuditLog.entity_type == "lead_form")
        .order_by(AuditLog.created_at, AuditLog.id)
    )
    return list(rows.scalars())


async def test_list_returns_one_with_url_and_snippet(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    owner = await make_user(db_session, settings, name="Owner")
    org = await make_org(db_session, owner, name='A&B <Co> "Quoted"')
    async with await client_for(app, db_session, owner.id, org.id) as c:
        response = await c.get(FORMS)
    assert response.status_code == 200
    (form,) = response.json()
    key = (await db_session.execute(select(LeadForm.public_key))).scalar_one()
    url = f"{settings.app_base_url}/f/{key}"
    assert form["enabled"] is True
    assert form["public_url"] == url
    assert form["key_rotated_at"] is None
    snippet = form["embed_snippet"]
    assert snippet.startswith(
        f'<iframe src="{url}" title="Contact A&amp;B &lt;Co&gt; &quot;Quoted&quot;"'
    )
    assert (
        'style="width:100%;max-width:640px;height:820px;border:0" loading="lazy"></iframe>'
        in snippet
    )
    assert f'<a href="{url}" target="_blank" rel="noopener">' in snippet
    assert "<Co>" not in snippet  # escaped
    assert "<script" not in snippet


async def test_first_open_creates_enabled_form(
    app: FastAPI, db_session: AsyncSession, settings: Settings, visitor: httpx.AsyncClient
) -> None:
    org = await new_org(db_session, settings)
    assert await db_session.scalar(select(func.count()).select_from(LeadForm)) == 0
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        (form,) = (await c.get(FORMS)).json()
    assert form["enabled"] is True
    key = form["public_url"].rsplit("/", 1)[1]
    assert (await visitor.get(form_url(key))).status_code == 200


async def test_list_is_idempotent(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        first = (await c.get(FORMS)).json()
        second = (await c.get(FORMS)).json()
        one = await c.get(f"{FORMS}/{first[0]['id']}")
    assert first == second
    assert one.json() == first[0]
    assert await db_session.scalar(select(func.count()).select_from(LeadForm)) == 1


async def test_disable_then_public_404_then_enable(
    app: FastAPI, db_session: AsyncSession, settings: Settings, visitor: httpx.AsyncClient
) -> None:
    org = await new_org(db_session, settings)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        (form,) = (await c.get(FORMS)).json()
        key = form["public_url"].rsplit("/", 1)[1]
        off = await c.patch(f"{FORMS}/{form['id']}", json={"enabled": False})
        assert off.status_code == 200
        assert off.json()["enabled"] is False
        got = await visitor.get(form_url(key))
        sent = await visitor.post(submit_url(key), json=body(), headers=from_ip("10.20.0.1"))
        for r in (got, sent):
            assert r.status_code == 404
            assert r.json()["error"]["message"] == UNAVAILABLE
        assert (await counts(db_session, org.id))["leads"] == 0
        on = await c.patch(f"{FORMS}/{form['id']}", json={"enabled": True})
        assert on.json()["enabled"] is True
        assert (await visitor.get(form_url(key))).status_code == 200
        assert (
            await visitor.post(submit_url(key), json=body(), headers=from_ip("10.20.0.2"))
        ).status_code == 200


async def test_toggle_audited(app: FastAPI, db_session: AsyncSession, settings: Settings) -> None:
    org = await new_org(db_session, settings)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        (form,) = (await c.get(FORMS)).json()
        url = f"{FORMS}/{form['id']}"
        await c.patch(url, json={"enabled": True})  # unchanged: nothing recorded
        assert await _audit(db_session, org.id) == []
        await c.patch(url, json={"enabled": False}, headers={"User-Agent": "TestAgent/1"})
        await c.patch(url, json={"enabled": False})  # unchanged
        await c.patch(url, json={"enabled": True})
    rows = await _audit(db_session, org.id)
    assert [r.action for r in rows] == ["lead_form.disabled", "lead_form.enabled"]
    assert all(r.actor_user_id == org.owner.id and str(r.entity_id) == form["id"] for r in rows)
    assert rows[0].user_agent == "TestAgent/1"


async def test_patch_validates_body(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        (form,) = (await c.get(FORMS)).json()
        url = f"{FORMS}/{form['id']}"
        assert (await c.patch(url, json={})).status_code == 422
        assert (await c.patch(url, json={"enabled": "maybe"})).status_code == 422
        assert (await c.patch(f"{FORMS}/not-a-uuid", json={"enabled": True})).status_code == 422


async def test_rotate_old_key_404_new_key_works(
    app: FastAPI, db_session: AsyncSession, settings: Settings, visitor: httpx.AsyncClient
) -> None:
    org = await new_org(db_session, settings)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        (form,) = (await c.get(FORMS)).json()
        old = form["public_url"].rsplit("/", 1)[1]
        rotated = await c.post(f"{FORMS}/{form['id']}/rotate-key")
        assert rotated.status_code == 200
        out = rotated.json()
        new = out["public_url"].rsplit("/", 1)[1]
        assert new != old
        assert out["id"] == form["id"]
        assert out["key_rotated_at"] is not None
        assert out["enabled"] is True
        assert old not in out["embed_snippet"]
        assert new in out["embed_snippet"]
        # The old address and any pasted snippet stop working at once; the new one works.
        assert (await visitor.get(form_url(old))).status_code == 404
        assert (
            await visitor.post(submit_url(old), json=body(), headers=from_ip("10.21.0.1"))
        ).status_code == 404
        assert (await visitor.get(form_url(new))).status_code == 200
        assert (
            await visitor.post(submit_url(new), json=body(), headers=from_ip("10.21.0.2"))
        ).status_code == 200
        assert (await c.get(FORMS)).json()[0] == out


async def test_rotate_audited_without_key_in_metadata(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        (form,) = (await c.get(FORMS)).json()
        old = form["public_url"].rsplit("/", 1)[1]
        out = (await c.post(f"{FORMS}/{form['id']}/rotate-key")).json()
    new = out["public_url"].rsplit("/", 1)[1]
    (row,) = await _audit(db_session, org.id)
    assert row.action == "lead_form.key_rotated"
    assert row.actor_user_id == org.owner.id
    assert row.metadata_ == {}
    assert old not in repr(row.__dict__)
    assert new not in repr(row.__dict__)


async def test_rotate_keeps_disabled_state(
    app: FastAPI, db_session: AsyncSession, settings: Settings, visitor: httpx.AsyncClient
) -> None:
    org = await new_org(db_session, settings)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        (form,) = (await c.get(FORMS)).json()
        await c.patch(f"{FORMS}/{form['id']}", json={"enabled": False})
        out = (await c.post(f"{FORMS}/{form['id']}/rotate-key")).json()
    assert out["enabled"] is False
    assert (await visitor.get(form_url(out["public_url"].rsplit("/", 1)[1]))).status_code == 404


async def test_foreign_form_404(
    app: FastAPI, db_session: AsyncSession, settings: Settings, visitor: httpx.AsyncClient
) -> None:
    a = await new_org(db_session, settings, name="Owner A")
    b = await new_org(db_session, settings, name="Owner B")
    async with await client_for(app, db_session, b.owner.id, b.id) as cb:
        (b_form,) = (await cb.get(FORMS)).json()
    b_key = b_form["public_url"].rsplit("/", 1)[1]
    async with await client_for(app, db_session, a.owner.id, a.id) as ca:
        await ca.get(FORMS)
        url = f"{FORMS}/{b_form['id']}"
        assert (await ca.get(url)).status_code == 404
        assert (await ca.patch(url, json={"enabled": False})).status_code == 404
        assert (await ca.post(f"{url}/rotate-key")).status_code == 404
        assert (await ca.get(f"{FORMS}/{uuid4()}")).status_code == 404
        # A's list shows only A's form.
        (own,) = (await ca.get(FORMS)).json()
        assert own["id"] != b_form["id"]
    # B is unchanged and its key still works publicly; nothing was audited for B.
    row = (
        await db_session.execute(
            text("SELECT enabled, public_key, key_rotated_at FROM lead_forms WHERE id = :i"),
            {"i": b_form["id"]},
        )
    ).one()
    assert (row.enabled, row.public_key, row.key_rotated_at) == (True, b_key, None)
    assert (await visitor.get(form_url(b_key))).status_code == 200
    assert await _audit(db_session, b.id) == []


async def test_snippet_escapes_the_url_too() -> None:
    """Review A6: the URL is escaped like the title, so a future odd base URL can't break out."""
    form = LeadForm(
        id=uuid4(),
        public_key="abc",
        company_name="Acme",
        enabled=True,
        updated_at=datetime.now(UTC),
    )
    out = form_service._out(form, 'https://x.example/"><script>')
    assert '"><script>' not in out.embed_snippet
    assert "&quot;&gt;&lt;script&gt;" in out.embed_snippet
