"""S1-006: the public lead form API (anonymous visitors, no cookies, no CSRF)."""

import re
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.modules.contacts import service as contacts
from app.modules.contacts.models import Contact
from app.modules.leads import service as leads
from app.modules.leads.lead_forms import public_service
from app.modules.leads.lead_forms.models import LeadForm
from app.modules.leads.models import Lead
from app.modules.leads.options import LeadStatus, ProjectType
from app.modules.leads.schemas import LeadFilters
from tests.leads.leadkit import LEADS, Org, client_for, new_org
from tests.leads.public_form.formkit import (
    UNAVAILABLE,
    anonymous,
    body,
    counts,
    disable,
    enabled_form,
    form_url,
    from_ip,
    submit_url,
)

UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


@pytest.fixture
async def visitor(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with anonymous(app) as c:
        yield c


async def _org_with_form(
    db: AsyncSession, settings: Settings, *, name: str = "Owner One"
) -> tuple[Org, LeadForm]:
    org = await new_org(db, settings, name=name)
    return org, await enabled_form(db, org.ctx)


def _error(response: httpx.Response) -> tuple[int, str, str]:
    error = response.json()["error"]
    return response.status_code, error["code"], error["message"]


def _fields(response: httpx.Response) -> list[str | None]:
    return [d["field"] for d in response.json()["error"]["details"] or []]


# --- AC1 ----------------------------------------------------------------------------------------


async def test_get_form_shows_company_name(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    _, form = await _org_with_form(db_session, settings)
    response = await visitor.get(form_url(form.public_key))
    assert response.status_code == 200
    assert response.json() == {"company_name": "Acme Builders"}
    assert "set-cookie" not in response.headers
    assert len(form.public_key) == 22  # token_urlsafe(16): 128 random bits


# --- AC2 ----------------------------------------------------------------------------------------


async def test_submit_creates_one_lead_and_contact(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    org, form = await _org_with_form(db_session, settings)
    response = await visitor.post(submit_url(form.public_key), json=body())
    assert response.status_code == 200, response.text
    assert response.json() == {"message": "Thanks, Acme Builders will be in touch."}
    assert "set-cookie" not in response.headers

    assert await counts(db_session, org.id) == {
        "leads": 1,
        "lead_contacts": 1,
        "history": 1,
        "contacts": 1,
        "submissions": 1,
    }
    page = await leads.list_leads(db_session, org.ctx, LeadFilters())
    out = await leads.get_lead(db_session, org.ctx, page.items[0].id)
    assert out.status is LeadStatus.NEW
    assert out.source == "website_form"
    assert out.origin == "public_form"
    assert out.title == "Hannah Homeowner"
    assert out.address == "12 Oak Street"
    assert out.project_type is ProjectType.KITCHEN
    assert out.notes == (
        "Submitted through the website form.\n"
        "Name: Hannah Homeowner\n"
        "Email: hannah@example.com\n"
        "Phone: (555) 010-2000\n"
        "Project address: 12 Oak Street\n"
        "\n"
        "We want a new kitchen.\nOpen plan, island."
    )
    contact = await db_session.get(Contact, out.contacts[0].contact_id)
    assert contact is not None
    assert (contact.type, contact.name, contact.email, contact.phone) == (
        "client",
        "Hannah Homeowner",
        "hannah@example.com",
        "(555) 010-2000",
    )
    assert contact.created_by_user_id is None


async def test_optional_fields_can_be_left_out(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    org, form = await _org_with_form(db_session, settings)
    minimal = {"submission_id": str(uuid4()), "name": "Min", "email": "min@example.com"}
    response = await visitor.post(submit_url(form.public_key), json=minimal)
    assert response.status_code == 200, response.text
    page = await leads.list_leads(db_session, org.ctx, LeadFilters())
    out = await leads.get_lead(db_session, org.ctx, page.items[0].id)
    assert (out.address, out.project_type) == (None, None)
    assert out.notes == "Submitted through the website form.\nName: Min\nEmail: min@example.com"


async def test_same_submission_id_twice_one_lead(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    org, form = await _org_with_form(db_session, settings)
    data = body()
    first = await visitor.post(submit_url(form.public_key), json=data)
    second = await visitor.post(submit_url(form.public_key), json=data)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert (await counts(db_session, org.id))["leads"] == 1
    third = await visitor.post(submit_url(form.public_key), json=body())  # a new page load
    assert third.status_code == 200
    assert (await counts(db_session, org.id))["leads"] == 2


# --- AC3 ----------------------------------------------------------------------------------------


async def test_existing_email_reuses_contact(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    org, form = await _org_with_form(db_session, settings)
    existing = await contacts.create_linked_contact(
        db_session, org.ctx, type="client", name="Original Name", email="pat@example.com", phone="1"
    )
    response = await visitor.post(
        submit_url(form.public_key),
        json=body(name="Someone Else", email="  PAT@Example.COM ", phone="999"),
    )
    assert response.status_code == 200, response.text
    assert (await counts(db_session, org.id))["contacts"] == 1
    row = await db_session.get(Contact, existing.id, populate_existing=True)
    assert row is not None
    assert (row.name, row.email, row.phone) == ("Original Name", "pat@example.com", "1")
    page = await leads.list_leads(db_session, org.ctx, LeadFilters())
    out = await leads.get_lead(db_session, org.ctx, page.items[0].id)
    assert [c.contact_id for c in out.contacts] == [existing.id]
    assert out.notes is not None
    assert "Name: Someone Else" in out.notes
    assert "Phone: 999" in out.notes  # what the visitor typed is kept in the lead


# --- AC4 ----------------------------------------------------------------------------------------


_INVALID: list[tuple[str, dict[str, Any], str]] = [
    ("missing name", body(name=...), "body.name"),
    ("blank name", body(name="   "), "body.name"),
    ("missing email", body(email=...), "body.email"),
    ("bad email", body(email="not-an-email"), "body.email"),
    ("overlong email", body(email="a" * 310 + "@example.com"), "body.email"),
    ("121-char name", body(name="n" * 121), "body.name"),
    ("2001-char message", body(message="m" * 2001), "body.message"),
    ("301-char address", body(address="a" * 301), "body.address"),
    ("41-char phone", body(phone="1" * 41), "body.phone"),
    ("letters in phone", body(phone="call me"), "body.phone"),
    ("tab in phone", body(phone="555\t1234"), "body.phone"),
    ("bad project type", body(project_type="castle"), "body.project_type"),
    ("NUL in name", body(name="Ann\x00"), "body.name"),
    ("control char in message", body(message="hi\x07"), "body.message"),
    ("newline in address", body(address="1 Road\nTown"), "body.address"),
    ("name of wrong type", body(name=12), "body.name"),
    ("bad submission id", body(submission_id="nope"), "body.submission_id"),
    ("missing submission id", body(submission_id=...), "body.submission_id"),
]


@pytest.mark.parametrize(("case", "data", "field"), _INVALID, ids=[c[0] for c in _INVALID])
async def test_validation_creates_nothing(
    visitor: httpx.AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    case: str,
    data: dict[str, Any],
    field: str,
) -> None:
    org, form = await _org_with_form(db_session, settings)
    response = await visitor.post(submit_url(form.public_key), json=data)
    assert response.status_code == 422, response.text
    assert field in _fields(response)
    assert set((await counts(db_session, org.id)).values()) == {0}


async def test_lone_surrogate_is_422_not_500(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    org, form = await _org_with_form(db_session, settings)
    raw = (
        '{"submission_id": "' + str(uuid4()) + '", "name": "Bad \\ud800", "email": "x@example.com"}'
    ).encode()
    response = await visitor.post(
        submit_url(form.public_key), content=raw, headers={"content-type": "application/json"}
    )
    assert response.status_code == 422
    assert set((await counts(db_session, org.id)).values()) == {0}


async def test_bidi_and_unicode_text_is_stored_not_500(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    org, form = await _org_with_form(db_session, settings)
    response = await visitor.post(
        submit_url(form.public_key),
        json=body(name="Zoë ‮abc", message="Ünïcode ✓ ‏ text", email="zoe@example.com"),
    )
    assert response.status_code == 200, response.text
    assert (await counts(db_session, org.id))["leads"] == 1


async def test_client_organization_id_is_ignored_extra_field(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    """Unknown fields are dropped, not echoed or rejected (AC7 is the cross-org case)."""
    org, form = await _org_with_form(db_session, settings)
    response = await visitor.post(
        submit_url(form.public_key), json=body(lead_id=str(uuid4()), status="won")
    )
    assert response.status_code == 200
    page = await leads.list_leads(db_session, org.ctx, LeadFilters())
    assert page.items[0].status is LeadStatus.NEW


# --- AC5 ----------------------------------------------------------------------------------------


async def test_honeypot_saves_possible_spam_lead_without_contact(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    org, form = await _org_with_form(db_session, settings)
    real = await visitor.post(submit_url(form.public_key), json=body(), headers=from_ip("10.1.0.1"))
    trapped = await visitor.post(
        submit_url(form.public_key),
        json=body(hp_k3x9="http://spam.example", email="bot@example.com"),
        headers=from_ip("10.1.0.2"),
    )
    # The visitor sees the same success; the lead is kept, flagged, with no contact record.
    assert trapped.status_code == real.status_code == 200
    assert trapped.json() == real.json()
    c = await counts(db_session, org.id)
    assert (c["leads"], c["lead_contacts"], c["contacts"], c["submissions"]) == (2, 1, 1, 2)
    spam = (await db_session.execute(select(Lead).where(Lead.possible_spam.is_(True)))).scalar_one()
    assert spam.organization_id == org.id
    assert spam.origin == "public_form"
    assert spam.notes is not None
    assert "Possible spam" in spam.notes
    assert "bot@example.com" in spam.notes  # what was typed is kept for the Owner to review
    assert "http://spam.example" not in spam.notes  # the trap's own value is never stored
    # Visible and counted only when asked for.
    normal = await leads.list_leads(db_session, org.ctx, LeadFilters())
    assert spam.id not in [i.id for i in normal.items]
    assert normal.total_count == 1
    only = await leads.list_leads(db_session, org.ctx, LeadFilters(possible_spam=True))
    assert [i.id for i in only.items] == [spam.id]
    assert only.items[0].possible_spam is True
    assert only.items[0].primary_contact is None


async def test_honeypot_spam_has_its_own_form_cap(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    org, form = await _org_with_form(db_session, settings)
    key = form.public_key  # a 429 rolls back and expires ORM objects shared with the test session
    for n in range(public_service.SPAM_FORM_LIMIT + 3):
        response = await visitor.post(
            submit_url(key),
            json=body(hp_k3x9="x"),
            headers=from_ip(f"10.9.{n // 200}.{n % 200 + 1}"),
        )
        expected = 200 if n < public_service.SPAM_FORM_LIMIT else 429
        assert response.status_code == expected  # over the cap: the standard 429, never a thank-you
        if expected == 429:
            assert response.json()["error"]["code"] == "rate_limited"
            assert response.headers["retry-after"]
    spam_saved = (
        await db_session.scalar(
            select(func.count()).select_from(Lead).where(Lead.possible_spam.is_(True))
        )
        or 0
    )
    assert spam_saved == public_service.SPAM_FORM_LIMIT
    # The 429s saved nothing: no ledger row either, so a later retry is not taken as a duplicate.
    assert (await counts(db_session, org.id))["submissions"] == public_service.SPAM_FORM_LIMIT
    # Real visitors keep their own budget.
    real = await visitor.post(submit_url(key), json=body(), headers=from_ip("10.8.0.1"))
    assert real.status_code == 200
    assert (await counts(db_session, org.id))["contacts"] == 1


async def test_honeypot_still_rate_limited_per_ip(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    _, form = await _org_with_form(db_session, settings)
    for _ in range(5):
        ok = await visitor.post(
            submit_url(form.public_key), json=body(hp_k3x9="x"), headers=from_ip("10.7.0.1")
        )
        assert ok.status_code == 200
    limited = await visitor.post(
        submit_url(form.public_key), json=body(hp_k3x9="x"), headers=from_ip("10.7.0.1")
    )
    assert limited.status_code == 429


async def test_honeypot_duplicate_submission_id_saves_one(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    org, form = await _org_with_form(db_session, settings)
    data = body(hp_k3x9="x")
    for n in (1, 2):
        r = await visitor.post(
            submit_url(form.public_key), json=data, headers=from_ip(f"10.6.0.{n}")
        )
        assert r.status_code == 200
    assert (await counts(db_session, org.id))["leads"] == 1


async def test_old_website_field_is_ignored(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    """The former honeypot name is now just an unknown field: a normal lead, never spam."""
    _, form = await _org_with_form(db_session, settings)
    r = await visitor.post(
        submit_url(form.public_key), json=body(website="http://x"), headers=from_ip("10.5.0.1")
    )
    assert r.status_code == 200
    spam = await db_session.scalar(
        select(func.count()).select_from(Lead).where(Lead.possible_spam.is_(True))
    )
    assert spam == 0


async def test_ip_rate_limit(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    org, form = await _org_with_form(db_session, settings)
    for _ in range(5):
        ok = await visitor.post(
            submit_url(form.public_key), json=body(), headers=from_ip("10.2.0.1")
        )
        assert ok.status_code == 200
    limited = await visitor.post(
        submit_url(form.public_key), json=body(), headers=from_ip("10.2.0.1")
    )
    assert limited.status_code == 429
    assert limited.json()["error"]["message"] == "Please try again later."
    assert 0 < int(limited.headers["retry-after"]) <= 600
    assert (await counts(db_session, org.id))["leads"] == 5
    other = await visitor.post(
        submit_url(form.public_key), json=body(), headers=from_ip("10.2.0.2")
    )
    assert other.status_code == 200
    # Counted before the form lookup, so guessing keys from one address is throttled too.
    for _ in range(5):
        await visitor.post(submit_url("x" * 22), json=body(), headers=from_ip("10.2.0.3"))
    guess = await visitor.post(submit_url("y" * 22), json=body(), headers=from_ip("10.2.0.3"))
    assert guess.status_code == 429


async def test_per_form_cap(
    visitor: httpx.AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(public_service, "SUBMIT_FORM_LIMIT", 3)
    org, form = await _org_with_form(db_session, settings)
    for n in range(3):
        ok = await visitor.post(
            submit_url(form.public_key), json=body(), headers=from_ip(f"10.3.0.{n + 1}")
        )
        assert ok.status_code == 200
    capped = await visitor.post(
        submit_url(form.public_key), json=body(), headers=from_ip("10.3.0.9")
    )
    assert capped.status_code == 429
    assert "retry-after" in capped.headers
    assert (await counts(db_session, org.id))["leads"] == 3
    # Another organization's form is not affected.
    _, other_form = await _org_with_form(db_session, settings, name="Owner Two")
    other = await visitor.post(
        submit_url(other_form.public_key), json=body(), headers=from_ip("10.3.0.10")
    )
    assert other.status_code == 200


async def test_view_rate_limit(
    visitor: httpx.AsyncClient,
    db_session: AsyncSession,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(public_service, "VIEW_IP_LIMIT", 2)
    _, form = await _org_with_form(db_session, settings)
    for _ in range(2):
        response = await visitor.get(form_url(form.public_key), headers=from_ip("10.4.0.1"))
        assert response.status_code == 200
    limited = await visitor.get(form_url(form.public_key), headers=from_ip("10.4.0.1"))
    assert limited.status_code == 429
    assert "retry-after" in limited.headers


async def test_body_too_large_413(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    org, form = await _org_with_form(db_session, settings)
    data = body(padding="p" * 17_000)  # valid fields plus an ignored extra
    response = await visitor.post(submit_url(form.public_key), json=data)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
    # An oversized AND invalid body is still 413: the size is checked before parsing.
    response = await visitor.post(
        submit_url(form.public_key),
        content=b"{" + b" " * 20_000,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413
    assert set((await counts(db_session, org.id)).values()) == {0}


async def test_missing_content_length_413(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    org, form = await _org_with_form(db_session, settings)

    async def chunks() -> AsyncIterator[bytes]:
        yield b'{"name": "Chunked", '
        yield b'"email": "c@example.com"}'

    response = await visitor.post(
        submit_url(form.public_key), content=chunks(), headers={"content-type": "application/json"}
    )
    assert "content-length" not in response.request.headers
    assert response.status_code == 413
    bad = await visitor.post(
        submit_url(form.public_key),
        content=b"{}",
        headers={"content-type": "application/json", "content-length": "abc"},
    )
    assert bad.status_code in (400, 413)  # never a 500
    assert set((await counts(db_session, org.id)).values()) == {0}


# --- AC6 ----------------------------------------------------------------------------------------


async def test_unknown_disabled_malformed_identical(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    org, _ = await _org_with_form(db_session, settings)
    _, disabled = await _org_with_form(db_session, settings, name="Owner Two")
    await disable(db_session, disabled.id)
    deleted_org, deleted_form = await _org_with_form(db_session, settings, name="Owner Three")
    await db_session.execute(
        text("UPDATE organizations SET deleted_at = now() WHERE id = :i"), {"i": deleted_org.id}
    )
    await db_session.commit()
    keys = [
        "A" * 22,  # well-formed, unknown
        disabled.public_key,
        deleted_form.public_key,
        "short",  # malformed: too short
        "bad key!" + "x" * 20,  # malformed: characters
        "k" * 65,  # malformed: too long
        "%00" + "a" * 20,  # NUL
    ]
    expected = (404, "not_found", UNAVAILABLE)
    for n, key in enumerate(keys):
        got = await visitor.get(form_url(key), headers=from_ip(f"10.5.0.{n}"))
        assert _error(got) == expected, key
        posted = await visitor.post(submit_url(key), json=body(), headers=from_ip(f"10.5.1.{n}"))
        assert _error(posted) == expected, key
    for org_id in (org.id, deleted_org.id):
        assert set((await counts(db_session, org_id)).values()) == {0}


# --- AC7 ----------------------------------------------------------------------------------------


async def test_two_orgs_isolated(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    a, a_form = await _org_with_form(db_session, settings, name="Owner A")
    b, b_form = await _org_with_form(db_session, settings, name="Owner B")
    b_before = await counts(db_session, b.id)
    response = await visitor.post(
        submit_url(a_form.public_key),
        json=body(organization_id=str(b.id), lead_form_id=str(b_form.id)),
    )
    assert response.status_code == 200
    assert (await counts(db_session, a.id))["leads"] == 1
    assert await counts(db_session, b.id) == b_before
    assert (await leads.list_leads(db_session, b.ctx, LeadFilters())).items == []

    # The same submission id on B's form is B's own: one lead each.
    same = body()
    for form in (a_form, b_form):
        ok = await visitor.post(submit_url(form.public_key), json=same)
        assert ok.status_code == 200
    assert (await counts(db_session, a.id))["leads"] == 2
    assert (await counts(db_session, b.id))["leads"] == 1


async def test_same_email_in_two_orgs_makes_a_contact_in_each(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    a, a_form = await _org_with_form(db_session, settings, name="Owner A")
    b, _ = await _org_with_form(db_session, settings, name="Owner B")
    b_contact = await contacts.create_linked_contact(
        db_session, b.ctx, type="client", name="B's Pat", email="pat@example.com", phone=None
    )
    response = await visitor.post(submit_url(a_form.public_key), json=body(email="pat@example.com"))
    assert response.status_code == 200
    page = await leads.list_leads(db_session, a.ctx, LeadFilters())
    out = await leads.get_lead(db_session, a.ctx, page.items[0].id)
    assert out.contacts[0].contact_id != b_contact.id
    assert (await counts(db_session, b.id))["contacts"] == 1


# --- AC8 ----------------------------------------------------------------------------------------


async def test_responses_reveal_no_ids(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    org, form = await _org_with_form(db_session, settings, name="Secret Owner Name")
    data = body()
    responses = [
        await visitor.get(form_url(form.public_key)),
        await visitor.post(submit_url(form.public_key), json=data),
        await visitor.post(submit_url(form.public_key), json=data),  # duplicate
        await visitor.post(submit_url(form.public_key), json=body(hp_k3x9="x")),  # honeypot
        await visitor.get(form_url("Z" * 22)),
    ]
    for response in responses:
        assert response.status_code in (200, 404)
        payload = response.json()
        blob = response.text
        error = payload.get("error")
        if error:  # the error envelope's request id is the only identifier allowed
            blob = blob.replace(error["request_id"], "")
        assert not UUID_RE.search(blob), blob
        assert str(org.id) not in blob
        assert "Secret Owner Name" not in blob
        assert org.owner.email not in blob


async def test_ensure_lead_form_requires_leads_manage(
    db_session: AsyncSession, settings: Settings
) -> None:
    from app.core.errors import PermissionDeniedError
    from app.core.permissions import Role
    from app.modules.leads.lead_forms import core
    from tests.leads.leadkit import member

    org = await new_org(db_session, settings)
    _, field_ctx = await member(db_session, settings, org, Role.FIELD)
    with pytest.raises(PermissionDeniedError):
        await core.ensure_lead_form(db_session, field_ctx)
    form = await core.ensure_lead_form(db_session, org.ctx)
    with pytest.raises(PermissionDeniedError):
        await core.get_lead_form(db_session, field_ctx, form.id)


async def test_ensure_lead_form_is_idempotent_and_refreshes_name(
    db_session: AsyncSession, settings: Settings
) -> None:
    from app.modules.leads.lead_forms import core

    org = await new_org(db_session, settings)
    first = await core.ensure_lead_form(db_session, org.ctx)
    assert first.enabled is True
    assert first.company_name == "Acme Builders"
    await db_session.execute(
        text("UPDATE organizations SET name = 'Renamed Builders' WHERE id = :i"), {"i": org.id}
    )
    await db_session.commit()
    second = await core.ensure_lead_form(db_session, org.ctx)
    assert (second.id, second.public_key) == (first.id, first.public_key)
    assert second.company_name == "Renamed Builders"
    forms = (
        await db_session.execute(select(LeadForm).where(LeadForm.organization_id == org.id))
    ).all()
    assert len(forms) == 1


# --- AC9 ----------------------------------------------------------------------------------------


async def test_lead_visible_in_list_unseen(
    app: FastAPI, visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    org, form = await _org_with_form(db_session, settings)
    response = await visitor.post(submit_url(form.public_key), json=body())
    assert response.status_code == 200
    async with await client_for(app, db_session, org.owner.id, org.id) as owner:
        listed = (await owner.get(LEADS, params={"status": "new"})).json()["items"]
    assert len(listed) == 1
    assert listed[0]["is_unseen"] is True
    assert listed[0]["title"] == "Hannah Homeowner"
    history = await leads.list_status_history(db_session, org.ctx, UUID(listed[0]["id"]))
    assert [(h.from_status, h.to_status, h.origin, h.changed_by) for h in history] == [
        (None, LeadStatus.NEW, "public_form", None)
    ]


async def test_spam_cap_counts_after_the_duplicate_check(
    visitor: httpx.AsyncClient, db_session: AsyncSession, settings: Settings
) -> None:
    """A retried `submission_id` is answered before the cap, so it doesn't use a second slot."""
    _, form = await _org_with_form(db_session, settings)
    key = form.public_key
    first = body(hp_k3x9="x")
    for n in range(public_service.SPAM_FORM_LIMIT - 1):
        ok = await visitor.post(
            submit_url(key), json=body(hp_k3x9="x"), headers=from_ip(f"10.6.0.{n + 1}")
        )
        assert ok.status_code == 200
    for _ in range(3):  # one slot used, however many times it is retried
        retry = await visitor.post(submit_url(key), json=first, headers=from_ip("10.6.1.1"))
        assert retry.status_code == 200
    last = await visitor.post(submit_url(key), json=body(hp_k3x9="x"), headers=from_ip("10.6.1.2"))
    assert last.status_code == 429  # slot 20 was used by `first`; this one is the 21st
