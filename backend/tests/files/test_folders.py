"""S1-012 AC1-AC5, AC7, AC12: default folders, folder create/rename/remove, moving files,
sharing flags and their audit trail."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.models import AuditLog
from app.modules.files.models import FileFolder, ProjectFile
from tests.files.folder_helpers import create_folder, default_folder, list_folders, move
from tests.files.helpers import (
    PDF_BYTES,
    FilesOrg,
    intent,
    make_project,
    make_ready_file,
    put_to_storage,
    upload_file,
)

DEFAULT_NAMES = ["Contracts", "Permits", "Photos", "Plans"]


async def _sharing_audit(db: AsyncSession, org_id: UUID) -> list[AuditLog]:
    rows = await db.execute(
        select(AuditLog)
        .where(AuditLog.organization_id == org_id, AuditLog.action == "files.sharing_changed")
        .order_by(AuditLog.created_at, AuditLog.id)
    )
    return list(rows.scalars())


# --- AC1: defaults ----------------------------------------------------------------------------


async def test_defaults_created_once(org_a: FilesOrg, db_session: AsyncSession) -> None:
    first = await list_folders(org_a.client, org_a.project_id)
    second = await list_folders(org_a.client, org_a.project_id)
    assert sorted(f["name"] for f in first) == DEFAULT_NAMES
    assert [f["id"] for f in first] == [f["id"] for f in second]
    assert all(f["is_default"] and f["parent_id"] is None and f["depth"] == 1 for f in first)
    count = await db_session.scalar(
        select(func.count())
        .select_from(FileFolder)
        .where(FileFolder.project_id == org_a.project_id)
    )
    assert count == 4


async def test_defaults_are_per_project(org_a: FilesOrg, db_session: AsyncSession) -> None:
    other = await make_project(db_session, org_a.organization_id, org_a.owner_id, name="Other")
    one = await list_folders(org_a.client, org_a.project_id)
    two = await list_folders(org_a.client, other)
    assert {f["id"] for f in one}.isdisjoint({f["id"] for f in two})
    assert len(two) == 4


async def test_removed_default_not_recreated(org_a: FilesOrg) -> None:
    plans = await default_folder(org_a, "Plans")
    assert (await org_a.client.delete(f"/api/v1/folders/{plans['id']}")).status_code == 204
    names = [f["name"] for f in await list_folders(org_a.client, org_a.project_id)]
    assert sorted(names) == ["Contracts", "Permits", "Photos"]


async def test_renamed_default_not_recreated(org_a: FilesOrg) -> None:
    plans = await default_folder(org_a, "Plans")
    renamed = await org_a.client.patch(f"/api/v1/folders/{plans['id']}", json={"name": "Drawings"})
    assert renamed.status_code == 200
    names = [f["name"] for f in await list_folders(org_a.client, org_a.project_id)]
    assert sorted(names) == ["Contracts", "Drawings", "Permits", "Photos"]


async def test_default_skipped_when_user_folder_has_its_name(
    org_a: FilesOrg, db_session: AsyncSession
) -> None:
    """A top-level folder named like a default (made before the first listing) wins; the other
    three defaults still appear and nothing fails."""
    folder_id = uuid4()
    db_session.add(
        FileFolder(
            id=folder_id,
            organization_id=org_a.organization_id,
            project_id=org_a.project_id,
            parent_id=None,
            path_ids=[folder_id],
            depth=1,
            name="plans",
        )
    )
    await db_session.commit()
    names = [f["name"] for f in await list_folders(org_a.client, org_a.project_id)]
    assert sorted(names) == ["Contracts", "Permits", "Photos", "plans"]
    assert len(await list_folders(org_a.client, org_a.project_id)) == 4  # and again: no failure


async def test_existing_files_are_unfiled(org_a: FilesOrg, db_session: AsyncSession) -> None:
    row = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="old.pdf")
    await list_folders(org_a.client, org_a.project_id)
    listed = await org_a.client.get(f"/api/v1/projects/{org_a.project_id}/files")
    assert [i["id"] for i in listed.json()["items"]] == [str(row.id)]
    assert listed.json()["items"][0]["folder_id"] is None


# --- AC2: create ------------------------------------------------------------------------------


async def test_create_nested_to_depth_3(org_a: FilesOrg) -> None:
    plans = await default_folder(org_a)
    level2 = await create_folder(org_a.client, org_a.project_id, "Structural", plans["id"])
    level3 = await create_folder(org_a.client, org_a.project_id, "Rev A", level2["id"])
    assert (level2["depth"], level3["depth"]) == (2, 3)
    assert level3["parent_id"] == level2["id"]
    assert level3["is_default"] is False
    assert (level3["visible_to_client"], level3["visible_to_subs"]) == (False, False)
    tree = {f["id"]: f for f in await list_folders(org_a.client, org_a.project_id)}
    assert tree[plans["id"]]["child_count"] == 1
    assert tree[level2["id"]]["child_count"] == 1
    assert tree[level3["id"]]["child_count"] == 0


async def test_fourth_level_422(org_a: FilesOrg) -> None:
    plans = await default_folder(org_a)
    level2 = await create_folder(org_a.client, org_a.project_id, "L2", plans["id"])
    level3 = await create_folder(org_a.client, org_a.project_id, "L3", level2["id"])
    response = await org_a.client.post(
        f"/api/v1/projects/{org_a.project_id}/folders",
        json={"name": "L4", "parent_id": level3["id"]},
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "folder_too_deep"
    assert "3 levels" in error["message"]


@pytest.mark.parametrize("second", ["structural", "STRUCTURAL", "  Structural  "])
async def test_duplicate_sibling_case_insensitive_422(org_a: FilesOrg, second: str) -> None:
    await create_folder(org_a.client, org_a.project_id, "Structural")
    response = await org_a.client.post(
        f"/api/v1/projects/{org_a.project_id}/folders", json={"name": second}
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "folder_name_taken"
    assert error["details"][0]["field"] == "body.name"
    assert "already exists" in error["message"]


async def test_duplicate_of_a_default_name_422(org_a: FilesOrg) -> None:
    await list_folders(org_a.client, org_a.project_id)
    response = await org_a.client.post(
        f"/api/v1/projects/{org_a.project_id}/folders", json={"name": "plans"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "folder_name_taken"


async def test_same_name_different_parent_ok(org_a: FilesOrg) -> None:
    plans = await default_folder(org_a, "Plans")
    permits = await default_folder(org_a, "Permits")
    await create_folder(org_a.client, org_a.project_id, "Drafts", plans["id"])
    await create_folder(org_a.client, org_a.project_id, "Drafts", permits["id"])
    await create_folder(org_a.client, org_a.project_id, "Drafts")  # top level too


async def test_same_name_in_another_project_ok(org_a: FilesOrg, db_session: AsyncSession) -> None:
    other = await make_project(db_session, org_a.organization_id, org_a.owner_id, name="Other")
    await create_folder(org_a.client, org_a.project_id, "Shared name")
    await create_folder(org_a.client, other, "Shared name")


async def test_removed_folder_name_can_be_reused(org_a: FilesOrg) -> None:
    folder = await create_folder(org_a.client, org_a.project_id, "Temp")
    assert (await org_a.client.delete(f"/api/v1/folders/{folder['id']}")).status_code == 204
    await create_folder(org_a.client, org_a.project_id, "Temp")


async def test_name_length_bounds(org_a: FilesOrg) -> None:
    url = f"/api/v1/projects/{org_a.project_id}/folders"
    assert (await org_a.client.post(url, json={"name": "x" * 80})).status_code == 201
    for bad in ("", "   ", "x" * 81):
        response = await org_a.client.post(url, json={"name": bad})
        assert response.status_code == 422, bad
        assert response.json()["error"]["details"][0]["field"] == "body.name"
    huge = await org_a.client.post(url, json={"name": "x" * 5000})
    assert huge.status_code == 422


@pytest.mark.parametrize(
    "raw",
    ["​", "‌", "⁠", "﻿", "\x00", "\x07", "‮", "​‌‍"],
)
async def test_invisible_only_names_are_422(org_a: FilesOrg, raw: str) -> None:
    response = await org_a.client.post(
        f"/api/v1/projects/{org_a.project_id}/folders", json={"name": raw}
    )
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_error"


async def test_name_is_cleaned(org_a: FilesOrg) -> None:
    folder = await create_folder(org_a.client, org_a.project_id, "  Roof\x00ing​/Slab‮ ")
    assert folder["name"] == "Roofing_Slab"
    # a zero-width space can't be used to dodge the duplicate check
    again = await org_a.client.post(
        f"/api/v1/projects/{org_a.project_id}/folders", json={"name": "Roof​ing_Slab"}
    )
    assert again.status_code == 422
    assert again.json()["error"]["code"] == "folder_name_taken"


async def test_nul_in_name_never_500(org_a: FilesOrg) -> None:
    created = await org_a.client.post(
        f"/api/v1/projects/{org_a.project_id}/folders", json={"name": "a\x00b"}
    )
    assert created.status_code == 201
    assert created.json()["name"] == "ab"
    folder = await default_folder(org_a)
    renamed = await org_a.client.patch(f"/api/v1/folders/{folder['id']}", json={"name": "z\x00"})
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "z"


async def test_create_with_bad_parent_404(org_a: FilesOrg) -> None:
    response = await org_a.client.post(
        f"/api/v1/projects/{org_a.project_id}/folders",
        json={"name": "X", "parent_id": str(uuid4())},
    )
    assert response.status_code == 404


async def test_create_under_removed_parent_404(org_a: FilesOrg) -> None:
    parent = await create_folder(org_a.client, org_a.project_id, "Gone")
    assert (await org_a.client.delete(f"/api/v1/folders/{parent['id']}")).status_code == 204
    response = await org_a.client.post(
        f"/api/v1/projects/{org_a.project_id}/folders",
        json={"name": "X", "parent_id": parent["id"]},
    )
    assert response.status_code == 404


async def test_create_with_parent_from_another_project_404(
    org_a: FilesOrg, db_session: AsyncSession
) -> None:
    other = await make_project(db_session, org_a.organization_id, org_a.owner_id, name="Other")
    foreign_parent = await create_folder(org_a.client, other, "Elsewhere")
    response = await org_a.client.post(
        f"/api/v1/projects/{org_a.project_id}/folders",
        json={"name": "X", "parent_id": foreign_parent["id"]},
    )
    assert response.status_code == 404


# --- AC3: rename and remove -------------------------------------------------------------------


async def test_rename_keeps_files(org_a: FilesOrg) -> None:
    folder = await create_folder(org_a.client, org_a.project_id, "Old")
    uploaded = await upload_file(org_a.client, org_a.project_id, "a.pdf", PDF_BYTES)
    assert (await move(org_a.client, uploaded["id"], folder["id"])).status_code == 200
    renamed = await org_a.client.patch(f"/api/v1/folders/{folder['id']}", json={"name": "New"})
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "New"
    assert renamed.json()["file_count"] == 1
    listed = await org_a.client.get(
        f"/api/v1/projects/{org_a.project_id}/files", params={"folder_id": folder["id"]}
    )
    assert [i["id"] for i in listed.json()["items"]] == [uploaded["id"]]


async def test_rename_to_sibling_name_422_and_case_change_ok(org_a: FilesOrg) -> None:
    a = await create_folder(org_a.client, org_a.project_id, "Alpha")
    await create_folder(org_a.client, org_a.project_id, "Beta")
    clash = await org_a.client.patch(f"/api/v1/folders/{a['id']}", json={"name": "BETA"})
    assert clash.status_code == 422
    assert clash.json()["error"]["code"] == "folder_name_taken"
    case_only = await org_a.client.patch(f"/api/v1/folders/{a['id']}", json={"name": "ALPHA"})
    assert case_only.status_code == 200
    assert case_only.json()["name"] == "ALPHA"
    empty = await org_a.client.patch(f"/api/v1/folders/{a['id']}", json={"name": ""})
    assert empty.status_code == 422


async def test_remove_nonempty_422(org_a: FilesOrg) -> None:
    folder = await create_folder(org_a.client, org_a.project_id, "Full")
    uploaded = await upload_file(org_a.client, org_a.project_id, "a.pdf", PDF_BYTES)
    await move(org_a.client, uploaded["id"], folder["id"])
    response = await org_a.client.delete(f"/api/v1/folders/{folder['id']}")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "folder_not_empty"
    assert "Move or remove the files first" in response.json()["error"]["message"]
    # removing the file makes the folder removable
    assert (await org_a.client.delete(f"/api/v1/files/{uploaded['id']}")).status_code == 204
    assert (await org_a.client.delete(f"/api/v1/folders/{folder['id']}")).status_code == 204


async def test_remove_folder_with_child_422(org_a: FilesOrg) -> None:
    parent = await create_folder(org_a.client, org_a.project_id, "Parent")
    child = await create_folder(org_a.client, org_a.project_id, "Child", parent["id"])
    blocked = await org_a.client.delete(f"/api/v1/folders/{parent['id']}")
    assert blocked.status_code == 422
    assert blocked.json()["error"]["code"] == "folder_not_empty"
    assert (await org_a.client.delete(f"/api/v1/folders/{child['id']}")).status_code == 204
    assert (await org_a.client.delete(f"/api/v1/folders/{parent['id']}")).status_code == 204


async def test_remove_empty_soft_deletes(org_a: FilesOrg, db_session: AsyncSession) -> None:
    folder = await create_folder(org_a.client, org_a.project_id, "Temp")
    assert (await org_a.client.delete(f"/api/v1/folders/{folder['id']}")).status_code == 204
    row = await db_session.get(FileFolder, UUID(folder["id"]), populate_existing=True)
    assert row is not None  # never hard-deleted
    assert row.deleted_at is not None
    assert row.deleted_by_user_id == org_a.owner_id
    assert (await org_a.client.get(f"/api/v1/folders/{folder['id']}")).status_code == 404
    assert (await org_a.client.delete(f"/api/v1/folders/{folder['id']}")).status_code == 404
    assert folder["id"] not in [f["id"] for f in await list_folders(org_a.client, org_a.project_id)]


async def test_defaults_can_be_removed_and_renamed(org_a: FilesOrg) -> None:
    photos = await default_folder(org_a, "Photos")
    renamed = await org_a.client.patch(f"/api/v1/folders/{photos['id']}", json={"name": "Pics"})
    assert renamed.status_code == 200
    assert (await org_a.client.delete(f"/api/v1/folders/{photos['id']}")).status_code == 204


async def test_remove_sends_unfinished_uploads_to_unfiled(
    org_a: FilesOrg, db_session: AsyncSession
) -> None:
    """A pending upload headed for a folder never ends up inside a removed folder."""
    folder = await create_folder(org_a.client, org_a.project_id, "Temp")
    created = await org_a.client.post(
        f"/api/v1/projects/{org_a.project_id}/files/uploads",
        json={"folder_id": folder["id"], "files": [intent("a.pdf", len(PDF_BYTES))]},
    )
    assert created.status_code == 201
    file_id = UUID(created.json()["uploads"][0]["file_id"])
    assert (await org_a.client.delete(f"/api/v1/folders/{folder['id']}")).status_code == 204
    row = await db_session.get(ProjectFile, file_id, populate_existing=True)
    assert row is not None
    assert row.folder_id is None


# --- AC4: move and upload ---------------------------------------------------------------------


async def test_move_and_list(org_a: FilesOrg) -> None:
    plans = await default_folder(org_a)
    uploaded = await upload_file(org_a.client, org_a.project_id, "a.pdf", PDF_BYTES)
    moved = await move(org_a.client, uploaded["id"], plans["id"])
    assert moved.status_code == 200
    assert moved.json()["folder_id"] == plans["id"]
    in_folder = await org_a.client.get(
        f"/api/v1/projects/{org_a.project_id}/files", params={"folder_id": plans["id"]}
    )
    assert [i["id"] for i in in_folder.json()["items"]] == [uploaded["id"]]
    top = await org_a.client.get(f"/api/v1/projects/{org_a.project_id}/files")
    assert top.json()["items"] == []
    assert (await default_folder(org_a))["file_count"] == 1
    reloaded = await org_a.client.get(f"/api/v1/files/{uploaded['id']}")
    assert reloaded.json()["folder_id"] == plans["id"]
    back = await move(org_a.client, uploaded["id"], None)
    assert back.status_code == 200
    assert back.json()["folder_id"] is None


async def test_move_requires_folder_id_key(org_a: FilesOrg) -> None:
    uploaded = await upload_file(org_a.client, org_a.project_id, "a.pdf", PDF_BYTES)
    response = await org_a.client.post(f"/api/v1/files/{uploaded['id']}/move", json={})
    assert response.status_code == 422


async def test_move_to_other_project_folder_404(org_a: FilesOrg, db_session: AsyncSession) -> None:
    other = await make_project(db_session, org_a.organization_id, org_a.owner_id, name="Other")
    foreign = await create_folder(org_a.client, other, "Elsewhere")
    uploaded = await upload_file(org_a.client, org_a.project_id, "a.pdf", PDF_BYTES)
    assert (await move(org_a.client, uploaded["id"], foreign["id"])).status_code == 404
    unchanged = await org_a.client.get(f"/api/v1/files/{uploaded['id']}")
    assert unchanged.json()["folder_id"] is None


async def test_move_to_removed_or_unknown_folder_404(org_a: FilesOrg) -> None:
    folder = await create_folder(org_a.client, org_a.project_id, "Gone")
    uploaded = await upload_file(org_a.client, org_a.project_id, "a.pdf", PDF_BYTES)
    assert (await org_a.client.delete(f"/api/v1/folders/{folder['id']}")).status_code == 204
    for folder_id in (folder["id"], uuid4()):
        assert (await move(org_a.client, uploaded["id"], folder_id)).status_code == 404


async def test_upload_into_folder(org_a: FilesOrg) -> None:
    plans = await default_folder(org_a)
    created = await org_a.client.post(
        f"/api/v1/projects/{org_a.project_id}/files/uploads",
        json={"folder_id": plans["id"], "files": [intent("a.pdf", len(PDF_BYTES))]},
    )
    assert created.status_code == 201
    ticket = created.json()["uploads"][0]
    assert (await put_to_storage(ticket["upload"], PDF_BYTES)).status_code == 200
    done = await org_a.client.post(f"/api/v1/files/{ticket['file_id']}/complete")
    assert done.json()["folder_id"] == plans["id"]


async def test_upload_into_foreign_or_removed_folder_404(
    org_a: FilesOrg, db_session: AsyncSession
) -> None:
    other = await make_project(db_session, org_a.organization_id, org_a.owner_id, name="Other")
    foreign = await create_folder(org_a.client, other, "Elsewhere")
    gone = await create_folder(org_a.client, org_a.project_id, "Gone")
    await org_a.client.delete(f"/api/v1/folders/{gone['id']}")
    for folder_id in (foreign["id"], gone["id"]):
        response = await org_a.client.post(
            f"/api/v1/projects/{org_a.project_id}/files/uploads",
            json={"folder_id": folder_id, "files": [intent("a.pdf", 10)]},
        )
        assert response.status_code == 404


# --- AC5: flags default off, AC7: audit ------------------------------------------------------


async def test_flags_default_off_everywhere(org_a: FilesOrg) -> None:
    for folder in await list_folders(org_a.client, org_a.project_id):
        assert (folder["visible_to_client"], folder["visible_to_subs"]) == (False, False)
    plans = await default_folder(org_a)
    created = await create_folder(org_a.client, org_a.project_id, "Mine", plans["id"])
    assert (created["visible_to_client"], created["visible_to_subs"]) == (False, False)
    uploaded = await upload_file(org_a.client, org_a.project_id, "a.pdf", PDF_BYTES)
    assert (uploaded["visible_to_client"], uploaded["visible_to_subs"]) == (False, False)
    moved = (await move(org_a.client, uploaded["id"], created["id"])).json()
    assert (moved["visible_to_client"], moved["visible_to_subs"]) == (False, False)


async def test_create_cannot_set_flags(org_a: FilesOrg) -> None:
    response = await org_a.client.post(
        f"/api/v1/projects/{org_a.project_id}/folders",
        json={"name": "Sneaky", "visible_to_client": True, "visible_to_subs": True},
    )
    assert response.status_code == 201
    assert response.json()["visible_to_client"] is False
    assert response.json()["visible_to_subs"] is False


async def test_set_folder_and_file_flags(org_a: FilesOrg) -> None:
    folder = await default_folder(org_a)
    url = f"/api/v1/folders/{folder['id']}"
    on = await org_a.client.patch(url, json={"visible_to_client": True})
    assert on.status_code == 200
    assert (on.json()["visible_to_client"], on.json()["visible_to_subs"]) == (True, False)
    both = await org_a.client.patch(url, json={"visible_to_subs": True})
    assert (both.json()["visible_to_client"], both.json()["visible_to_subs"]) == (True, True)
    uploaded = await upload_file(org_a.client, org_a.project_id, "a.pdf", PDF_BYTES)
    sharing = f"/api/v1/files/{uploaded['id']}/sharing"
    shared = await org_a.client.patch(sharing, json={"visible_to_subs": True})
    assert shared.status_code == 200
    assert (shared.json()["visible_to_client"], shared.json()["visible_to_subs"]) == (False, True)
    again = await org_a.client.get(f"/api/v1/files/{uploaded['id']}")
    assert again.json()["visible_to_subs"] is True
    for bad in ("yes", 1, "true"):  # non-booleans are refused
        response = await org_a.client.patch(sharing, json={"visible_to_client": bad})
        assert response.status_code == 422


async def test_moving_does_not_change_flags(org_a: FilesOrg) -> None:
    plans = await default_folder(org_a)
    uploaded = await upload_file(org_a.client, org_a.project_id, "a.pdf", PDF_BYTES)
    sharing = f"/api/v1/files/{uploaded['id']}/sharing"
    await org_a.client.patch(sharing, json={"visible_to_client": True})
    moved = await move(org_a.client, uploaded["id"], plans["id"])
    assert moved.json()["visible_to_client"] is True
    assert (await default_folder(org_a))["visible_to_client"] is False


async def test_share_impact_counts(org_a: FilesOrg, db_session: AsyncSession) -> None:
    plans = await default_folder(org_a)
    sub = await create_folder(org_a.client, org_a.project_id, "Sub", plans["id"])
    sub2 = await create_folder(org_a.client, org_a.project_id, "Sub2", sub["id"])
    unrelated = await create_folder(org_a.client, org_a.project_id, "Unrelated")
    placements: list[tuple[str, dict[str, Any]]] = [
        ("one.pdf", plans),
        ("two.pdf", sub),
        ("three.pdf", sub2),
        ("four.pdf", unrelated),
    ]
    rows: list[ProjectFile] = []
    for name, folder in placements:
        row = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name=name)
        row.folder_id = UUID(folder["id"])
        rows.append(row)
    rows[1].visible_to_client = True  # two.pdf
    rows[2].visible_to_client = True  # three.pdf
    rows[0].visible_to_subs = True  # one.pdf
    rows[3].visible_to_client = True  # outside the subtree: never counted
    gone = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="gone.pdf")
    gone.folder_id = UUID(plans["id"])
    gone.visible_to_client = True
    gone.deleted_at = datetime.now(UTC)
    pending = await make_ready_file(
        db_session, org_a.ctx, org_a.project_id, name="pend.pdf", status="pending"
    )
    pending.folder_id = UUID(plans["id"])
    pending.visible_to_client = True
    await db_session.commit()

    url = f"/api/v1/folders/{plans['id']}/share-impact"
    client_impact = await org_a.client.get(url, params={"audience": "client"})
    assert client_impact.json() == {"file_count": 3, "shared_file_count": 2}
    default_impact = await org_a.client.get(url)  # audience defaults to client
    assert default_impact.json() == {"file_count": 3, "shared_file_count": 2}
    subs_impact = await org_a.client.get(url, params={"audience": "sub"})
    assert subs_impact.json() == {"file_count": 3, "shared_file_count": 1}
    leaf = await org_a.client.get(f"/api/v1/folders/{sub2['id']}/share-impact")
    assert leaf.json() == {"file_count": 1, "shared_file_count": 1}
    bad = await org_a.client.get(url, params={"audience": "everyone"})
    assert bad.status_code == 422


async def test_sharing_audited_only_on_change(org_a: FilesOrg, db_session: AsyncSession) -> None:
    folder = await default_folder(org_a)
    folder_url = f"/api/v1/folders/{folder['id']}"
    uploaded = await upload_file(org_a.client, org_a.project_id, "a.pdf", PDF_BYTES)
    file_url = f"/api/v1/files/{uploaded['id']}/sharing"
    assert await _sharing_audit(db_session, org_a.organization_id) == []

    # no change: nothing recorded
    await org_a.client.patch(folder_url, json={"visible_to_client": False})
    await org_a.client.patch(folder_url, json={"name": "Plans2"})
    await org_a.client.patch(file_url, json={})
    assert await _sharing_audit(db_session, org_a.organization_id) == []

    # on, the same value again, off; both flags in one call give two rows
    await org_a.client.patch(folder_url, json={"visible_to_client": True})
    await org_a.client.patch(folder_url, json={"visible_to_client": True})
    await org_a.client.patch(folder_url, json={"visible_to_client": False})
    await org_a.client.patch(file_url, json={"visible_to_client": True, "visible_to_subs": True})
    rows = await _sharing_audit(db_session, org_a.organization_id)
    summary = [
        (
            r.entity_type,
            str(r.entity_id),
            r.metadata_["audience"],
            r.metadata_["from"],
            r.metadata_["to"],
        )
        for r in rows
    ]
    assert len(summary) == 4
    assert set(summary) == {
        ("folder", folder["id"], "client", False, True),
        ("folder", folder["id"], "client", True, False),
        ("file", uploaded["id"], "client", False, True),
        ("file", uploaded["id"], "sub", False, True),
    }
    assert all(r.actor_user_id == org_a.owner_id for r in rows)
    assert {r.metadata_["name"] for r in rows if r.entity_type == "folder"} == {"Plans2"}
    assert {r.metadata_["name"] for r in rows if r.entity_type == "file"} == {"a.pdf"}
    assert {r.metadata_["project_id"] for r in rows} == {str(org_a.project_id)}


async def test_get_folder(org_a: FilesOrg) -> None:
    folder = await default_folder(org_a)
    response = await org_a.client.get(f"/api/v1/folders/{folder['id']}")
    assert response.status_code == 200
    assert response.json() == folder


# --- AC12: empty folder -----------------------------------------------------------------------


async def test_empty_folder_lists_nothing(org_a: FilesOrg) -> None:
    folder = await create_folder(org_a.client, org_a.project_id, "Empty")
    assert folder["file_count"] == 0
    listed = await org_a.client.get(
        f"/api/v1/projects/{org_a.project_id}/files", params={"folder_id": folder["id"]}
    )
    assert listed.json()["items"] == []
