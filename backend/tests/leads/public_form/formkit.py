"""Shared builders for the public lead form tests (S1-006)."""

from typing import Any
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.contacts.models import Contact
from app.modules.leads.lead_forms import core
from app.modules.leads.lead_forms.models import LeadForm, LeadFormSubmission
from app.modules.leads.models import Lead, LeadContact, LeadStatusChange
from tests.helpers.client import IP_HEADER

PUBLIC = "/api/v1/public/lead-forms"
UNAVAILABLE = "This form isn't available."


def form_url(key: str) -> str:
    return f"{PUBLIC}/{key}"


def submit_url(key: str) -> str:
    return f"{PUBLIC}/{key}/submissions"


def anonymous(app: FastAPI) -> httpx.AsyncClient:
    """A visitor's browser inside a third-party frame: no cookies, no CSRF header."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def from_ip(address: str) -> dict[str, str]:
    return {IP_HEADER: address}


def body(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "submission_id": str(uuid4()),
        "name": "Hannah Homeowner",
        "email": "hannah@example.com",
        "phone": "(555) 010-2000",
        "address": "12 Oak Street",
        "project_type": "kitchen",
        "message": "We want a new kitchen.\nOpen plan, island.",
        "hp_k3x9": "",
    }
    data.update(overrides)
    return {k: v for k, v in data.items() if v is not ...}


async def enabled_form(db: AsyncSession, ctx: TenantContext) -> LeadForm:
    return await core.ensure_lead_form(db, ctx)


async def disable(db: AsyncSession, form_id: UUID) -> None:
    await db.execute(text("UPDATE lead_forms SET enabled = false WHERE id = :i"), {"i": form_id})
    await db.commit()


async def counts(db: AsyncSession, org_id: UUID) -> dict[str, int]:
    out: dict[str, int] = {}
    for name, model in (
        ("leads", Lead),
        ("lead_contacts", LeadContact),
        ("history", LeadStatusChange),
        ("contacts", Contact),
        ("submissions", LeadFormSubmission),
    ):
        out[name] = (
            await db.scalar(
                select(func.count()).select_from(model).where(model.organization_id == org_id)
            )
            or 0
        )
    return out
