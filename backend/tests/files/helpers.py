"""Shared helpers for the files tests (S1-011)."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import uuid7
from app.core.tenancy import TenantContext
from app.modules.files.models import ProjectFile
from app.modules.files.service import storage_key
from app.modules.files.types import ALLOWED, extension_of
from app.modules.projects.models import Project, ProjectTeamMember
from tests.helpers.client import ApiClient

PDF_BYTES = b"%PDF-1.4\n% test file\n" + b"0" * 200


async def make_project(
    db: AsyncSession,
    organization_id: UUID,
    created_by: UUID,
    *,
    team: tuple[UUID, ...] = (),
    name: str = "Smith Kitchen",
    archived: bool = False,
) -> UUID:
    """A project row (committed) with `team` as team members.

    S1-008 provides the projects table; until then this writes the S1-011 stub model. The
    columns used here exist with the same names in S1-008's model, so only the import changes
    at merge (or switch to S1-008's test factory)."""
    project = Project(
        organization_id=organization_id,
        number=f"T-{uuid4().hex[:8]}",
        name=name,
        created_by_user_id=created_by,
        deleted_at=datetime.now(UTC) if archived else None,
    )
    db.add(project)
    await db.flush()
    for user_id in team:
        db.add(
            ProjectTeamMember(
                organization_id=organization_id, project_id=project.id, user_id=user_id
            )
        )
    await db.commit()
    return project.id


async def make_ready_file(
    db: AsyncSession,
    ctx: TenantContext,
    project_id: UUID,
    *,
    name: str = "plans.pdf",
    size_bytes: int = 1234,
    uploaded_at: datetime | None = None,
    status: str = "ready",
    uploaded_by: UUID | None = None,
) -> ProjectFile:
    """A file row written directly (no stored object): for list/search/permission tests."""
    ext = extension_of(name) or "pdf"
    file_type = ALLOWED[ext]
    file_id = uuid7()
    row = ProjectFile(
        id=file_id,
        organization_id=ctx.organization_id,
        project_id=project_id,
        name=name,
        extension=ext,
        mime_type=file_type.mime,
        kind=file_type.kind.value,
        size_bytes=size_bytes,
        storage_key=storage_key(ctx.organization_id, project_id, file_id),
        status=status,
        uploaded_by_user_id=uploaded_by or ctx.user_id,
        uploaded_at=(uploaded_at or datetime.now(UTC)) if status == "ready" else None,
    )
    db.add(row)
    await db.commit()
    return row


def intent(name: str, size: int, declared: str | None = "") -> dict[str, Any]:
    return {"name": name, "size_bytes": size, "declared_type": declared}


async def put_to_storage(upload: dict[str, Any], data: bytes) -> httpx.Response:
    """What the browser does: PUT the raw bytes to the presigned URL with exactly the returned
    headers (Content-Length is set by the client from the body)."""
    async with httpx.AsyncClient(timeout=30) as storage_client:
        return await storage_client.request(
            upload["method"], upload["url"], content=data, headers=upload["headers"]
        )


async def upload_file(
    client: ApiClient,
    project_id: UUID,
    name: str,
    data: bytes,
    declared: str | None = "",
) -> dict[str, Any]:
    """The whole browser flow: intent, PUT to storage, complete. Returns the FileOut JSON."""
    created = await client.post(
        f"/api/v1/projects/{project_id}/files/uploads",
        json={"files": [intent(name, len(data), declared)]},
    )
    assert created.status_code == 201, created.text
    ticket = created.json()["uploads"][0]
    put = await put_to_storage(ticket["upload"], data)
    assert put.status_code == 200, put.text
    done = await client.post(f"/api/v1/files/{ticket['file_id']}/complete")
    assert done.status_code == 200, done.text
    body: dict[str, Any] = done.json()
    return body


@dataclass
class FilesOrg:
    """An organization with an Owner, one project and a signed-in owner client."""

    organization_id: UUID
    owner_id: UUID
    project_id: UUID
    ctx: TenantContext
    client: ApiClient
