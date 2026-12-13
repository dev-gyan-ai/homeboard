"""Helpers for the folder and sharing tests (S1-012)."""

from typing import Any
from uuid import UUID

from tests.files.helpers import FilesOrg
from tests.helpers.client import ApiClient


async def list_folders(client: ApiClient, project_id: UUID) -> list[dict[str, Any]]:
    response = await client.get(f"/api/v1/projects/{project_id}/folders")
    assert response.status_code == 200, response.text
    body: list[dict[str, Any]] = response.json()
    return body


async def create_folder(
    client: ApiClient, project_id: UUID, name: str, parent_id: str | UUID | None = None
) -> dict[str, Any]:
    response = await client.post(
        f"/api/v1/projects/{project_id}/folders",
        json={"name": name, "parent_id": str(parent_id) if parent_id else None},
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def default_folder(org: FilesOrg, name: str = "Plans") -> dict[str, Any]:
    """One of the default folders (created on first listing)."""
    for folder in await list_folders(org.client, org.project_id):
        if folder["name"] == name:
            return folder
    raise AssertionError(f"no default folder {name}")


async def move(client: ApiClient, file_id: str | UUID, folder_id: str | UUID | None) -> Any:
    return await client.post(
        f"/api/v1/files/{file_id}/move",
        json={"folder_id": str(folder_id) if folder_id else None},
    )
