"""Contacts routes. No router prefix: routes declare full paths (`/contacts/...`)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse

from app.core.db import DbSession
from app.core.errors import ErrorBody, request_id_of
from app.core.pagination import DEFAULT_LIMIT, CursorParam, LimitParam
from app.core.permissions import Perm, require_permission
from app.core.tenancy import TenantContext
from app.modules.contacts import service
from app.modules.contacts.schemas import (
    ContactCreate,
    ContactDuplicateConflict,
    ContactOut,
    ContactPage,
    ContactType,
    ContactUpdate,
)

router = APIRouter(tags=["contacts"])

Manager = Annotated[TenantContext, require_permission(Perm.CONTACTS_MANAGE)]


@router.get("/contacts")
async def list_contacts(
    ctx: Manager,
    db: DbSession,
    q: Annotated[str | None, Query(max_length=100)] = None,
    type: ContactType | None = None,
    cursor: CursorParam = None,
    limit: LimitParam = DEFAULT_LIMIT,
) -> ContactPage:
    """Active contacts sorted by name; `q` matches name, company, email or phone."""
    return await service.list_contacts(db, ctx, q=q, type=type, cursor=cursor, limit=limit)


@router.post(
    "/contacts",
    status_code=201,
    response_model=ContactOut,
    responses={
        409: {
            "model": ContactDuplicateConflict,
            "description": "Possible duplicate (error.code = possible_duplicate); resend with "
            "confirm_duplicate = true to save anyway",
        }
    },
)
async def create_contact(
    body: ContactCreate, request: Request, ctx: Manager, db: DbSession
) -> ContactOut | JSONResponse:
    try:
        return await service.create_contact(db, ctx, body)
    except service.PossibleDuplicateError as exc:
        conflict = ContactDuplicateConflict(
            error=ErrorBody(
                code=exc.code,
                message=exc.message,
                details=None,
                request_id=request_id_of(request.scope.get("state")),
            ),
            duplicates=exc.duplicates,
        )
        return JSONResponse(status_code=409, content=conflict.model_dump(mode="json"))


@router.get("/contacts/{contact_id}")
async def get_contact(contact_id: UUID, ctx: Manager, db: DbSession) -> ContactOut:
    return await service.get_contact(db, ctx, contact_id)


@router.patch("/contacts/{contact_id}")
async def update_contact(
    contact_id: UUID, body: ContactUpdate, ctx: Manager, db: DbSession
) -> ContactOut:
    return await service.update_contact(db, ctx, contact_id, body)


@router.delete("/contacts/{contact_id}", status_code=204, response_class=Response)
async def archive_contact(contact_id: UUID, ctx: Manager, db: DbSession) -> None:
    """Archive (soft delete). The contact leaves lists and pickers; references keep its name."""
    await service.archive_contact(db, ctx, contact_id)
