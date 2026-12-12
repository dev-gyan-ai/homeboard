"""S1-011 AC3 (limits and types, enforced by the server) and AC9 (keys never come from client
text). Every bad input is a 4xx in the standard envelope, never a 500."""

import json
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage
from app.modules.files import service
from app.modules.files.models import ProjectFile
from app.modules.files.types import MAX_FILE_BYTES
from tests.files.helpers import PDF_BYTES, FilesOrg, intent


def _uploads_url(org: FilesOrg) -> str:
    return f"/api/v1/projects/{org.project_id}/files/uploads"


async def _post(org: FilesOrg, *files: dict[str, Any], **extra: Any) -> Any:
    return await org.client.post(_uploads_url(org), json={"files": list(files), **extra})


async def _row_count(db: AsyncSession, org: FilesOrg) -> int:
    count = await db.scalar(
        select(func.count())
        .select_from(ProjectFile)
        .where(ProjectFile.organization_id == org.organization_id)
    )
    return int(count or 0)


def _details(response: Any) -> list[dict[str, Any]]:
    assert response.status_code == 422, response.text
    body = response.json()["error"]
    assert body["code"] == "validation_error"
    details: list[dict[str, Any]] = body["details"]
    return details


async def test_twenty_one_files_rejected(org_a: FilesOrg, db_session: AsyncSession) -> None:
    files = [intent(f"p{i}.pdf", 10) for i in range(21)]
    details = _details(await _post(org_a, *files))
    assert details == [
        {
            "field": "body.files",
            "code": "too_many_files",
            "message": "You can upload up to 20 files at a time.",
        }
    ]
    assert await _row_count(db_session, org_a) == 0
    twenty = await _post(org_a, *[intent(f"p{i}.pdf", 10) for i in range(20)])
    assert twenty.status_code == 201
    assert len(twenty.json()["uploads"]) == 20


async def test_file_over_100_mb_names_file_and_limit(
    org_a: FilesOrg, db_session: AsyncSession
) -> None:
    details = _details(await _post(org_a, intent("site-photos.zip", MAX_FILE_BYTES + 1)))
    assert details == [
        {
            "field": "body.files.0.size_bytes",
            "code": "file_too_large",
            "message": "site-photos.zip is larger than 100 MB.",
        }
    ]
    assert await _row_count(db_session, org_a) == 0
    exact = await _post(org_a, intent("site-photos.zip", MAX_FILE_BYTES))
    assert exact.status_code == 201


@pytest.mark.parametrize(
    "name",
    [
        "setup.exe",
        "logo.svg",
        "app.js",
        "page.html",
        "page.htm",
        "run.bat",
        "script.sh",
        "macro.docm",
        "tool.msi",
        "Plans.PDF.exe",
        "archive.tar.gz",
    ],
)
async def test_disallowed_types_rejected(org_a: FilesOrg, name: str) -> None:
    (detail,) = _details(await _post(org_a, intent(name, 10)))
    assert detail["field"] == "body.files.0.name"
    assert detail["code"] == "file_type_not_allowed"
    assert detail["message"] == f"{name}: this type of file can't be uploaded."


@pytest.mark.parametrize("name", ["README", "noext.", ".pdf", "   .jpg"])
async def test_name_without_type_rejected(org_a: FilesOrg, name: str) -> None:
    (detail,) = _details(await _post(org_a, intent(name, 10)))
    assert detail["code"] == "file_type_not_allowed"


async def test_declared_type_must_match_extension(org_a: FilesOrg) -> None:
    (detail,) = _details(await _post(org_a, intent("invoice.pdf", 10, "application/x-msdownload")))
    assert detail == {
        "field": "body.files.0.declared_type",
        "code": "declared_type_mismatch",
        "message": "invoice.pdf doesn't look like a .pdf file.",
    }
    for name, declared in (("photo.jpg", "image/svg+xml"), ("notes.txt", "text/html")):
        (detail,) = _details(await _post(org_a, intent(name, 10, declared)))
        assert detail["code"] == "declared_type_mismatch"


@pytest.mark.parametrize(
    ("name", "declared", "mime", "kind"),
    [
        ("IMG_0001.HEIC", "", "image/heic", "image"),
        ("IMG_0002.heic", None, "image/heic", "image"),
        ("IMG_0003.heif", "image/heif", "image/heif", "image"),
        ("photo.jpeg", "image/jpeg", "image/jpeg", "image"),
        ("photo.JPG", "IMAGE/JPEG; charset=binary", "image/jpeg", "image"),
        ("scan.tiff", "image/tiff", "image/tiff", "image"),
        (
            "budget.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "document",
        ),
        ("list.csv", "application/vnd.ms-excel", "text/csv", "document"),
        ("notes.txt", "text/plain", "text/plain", "document"),
        ("old.doc", "application/msword", "application/msword", "document"),
        ("plan.dwg", "application/acad", "image/vnd.dwg", "other"),
        ("bundle.zip", "application/x-zip-compressed", "application/zip", "other"),
        ("contract.pdf", "application/octet-stream", "application/pdf", "document"),
    ],
)
async def test_allowed_types_accepted_with_canonical_type(
    org_a: FilesOrg,
    db_session: AsyncSession,
    name: str,
    declared: str | None,
    mime: str,
    kind: str,
) -> None:
    response = await _post(org_a, intent(name, 10, declared))
    assert response.status_code == 201, response.text
    ticket = response.json()["uploads"][0]
    assert ticket["upload"]["headers"] == {"Content-Type": mime}
    row = await db_session.get(ProjectFile, UUID(ticket["file_id"]))
    assert row is not None
    assert (row.mime_type, row.kind, row.status) == (mime, kind, "pending")


async def test_one_bad_file_creates_nothing_and_lists_every_problem(
    org_a: FilesOrg, db_session: AsyncSession
) -> None:
    details = _details(
        await _post(
            org_a,
            intent("ok.pdf", 10),
            intent("virus.exe", 10),
            intent("huge.pdf", MAX_FILE_BYTES + 5, "image/png"),
        )
    )
    assert [(d["field"], d["code"]) for d in details] == [
        ("body.files.1.name", "file_type_not_allowed"),
        ("body.files.2.declared_type", "declared_type_mismatch"),
        ("body.files.2.size_bytes", "file_too_large"),
    ]
    assert await _row_count(db_session, org_a) == 0


@pytest.mark.parametrize(
    "size",
    ["100", 1.5, 10.0, True, None, -1, 0, 10**30, "1e3", "١٢٣"],
)
async def test_bad_sizes_are_422(org_a: FilesOrg, size: Any) -> None:
    response = await _post(org_a, {"name": "a.pdf", "size_bytes": size})
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_error"


async def test_huge_number_literal_is_422(org_a: FilesOrg) -> None:
    """A JSON number too big for a float (1e400) is not a 500."""
    response = await org_a.client.post(
        _uploads_url(org_a),
        content=b'{"files": [{"name": "a.pdf", "size_bytes": 1e400}]}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "body",
    [
        {"files": []},
        {"files": "a.pdf"},
        {},
        {"files": [{"name": "", "size_bytes": 1}]},
        {"files": [{"name": "x" * 252 + ".pdf", "size_bytes": 1}]},
        {"files": [{"name": 5, "size_bytes": 1}]},
        {"files": [{"name": "a.pdf", "size_bytes": 1, "declared_type": "x" * 101}]},
        {"files": [{"name": "a.pdf", "size_bytes": 1}], "folder_id": "not-a-uuid"},
        {"files": [{"name": "a.pdf", "size_bytes": 1} for _ in range(201)]},
    ],
)
async def test_malformed_bodies_are_422(org_a: FilesOrg, body: dict[str, Any]) -> None:
    response = await org_a.client.post(_uploads_url(org_a), json=body)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_error"


@pytest.mark.parametrize(
    "name",
    [
        "   ",
        "\x00\x01\x02",
        "\u202e\u202d",
        "\x7f",
        # A5: zero-width characters and the BOM must not make a name that looks empty
        "\u200b",
        "\ufeff\u2060",
        " \u200c \u200d ",
        "\u200b\u200c\u200d\u2060\ufeff",
    ],
)
async def test_names_that_clean_to_nothing_are_422(org_a: FilesOrg, name: str) -> None:
    (detail,) = _details(await _post(org_a, intent(name, 10)))
    assert detail == {
        "field": "body.files.0.name",
        "code": "name_invalid",
        "message": "A file needs a name.",
    }


async def test_names_are_cleaned_and_never_reach_the_key(
    org_a: FilesOrg, db_session: AsyncSession
) -> None:
    """AC9: control and bidi characters are dropped, slashes replaced, NFC applied; the storage
    key is built from ids only."""
    files = [
        intent("../../etc/passwd\\x.pdf", 10),
        intent("invoice\u202efdp.exe.pdf", 10),
        intent("Cafe\u0301 plan\x00.pdf", 10),
    ]
    response = await org_a.client.post(
        _uploads_url(org_a),
        content=json.dumps({"files": files}, ensure_ascii=True).encode("ascii"),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 201, response.text
    names = [t["name"] for t in response.json()["uploads"]]
    assert names == [
        ".._.._etc_passwd_x.pdf",
        "invoicefdp.exe.pdf",
        "Caf\u00e9 plan.pdf",
    ]
    for ticket in response.json()["uploads"]:
        row = await db_session.get(ProjectFile, UUID(ticket["file_id"]))
        assert row is not None
        assert row.storage_key == service.storage_key(
            org_a.organization_id, org_a.project_id, row.id
        )
        assert ".." not in row.storage_key
        assert "passwd" not in ticket["upload"]["url"]


async def test_folder_target_is_not_found_before_folders_exist(org_a: FilesOrg) -> None:
    """The S1-012 hook stub: no folders yet, so any folder id is 404."""
    response = await _post(
        org_a, intent("a.pdf", 10), folder_id="00000000-0000-7000-8000-000000000001"
    )
    assert response.status_code == 404
    assert response.json()["error"]["message"] == "Folder not found."


async def test_size_mismatch_on_complete_deletes_object(
    org_a: FilesOrg, db_session: AsyncSession
) -> None:
    """AC3: the stored size is verified on complete. An object of another size (here written
    behind the signed URL's back) is deleted and the upload discarded."""
    response = await _post(org_a, intent("plans.pdf", len(PDF_BYTES)))
    ticket = response.json()["uploads"][0]
    key = service.storage_key(org_a.organization_id, org_a.project_id, UUID(ticket["file_id"]))
    await storage.put_object(key, PDF_BYTES + b"extra", content_type="application/pdf")

    done = await org_a.client.post(f"/api/v1/files/{ticket['file_id']}/complete")
    assert done.status_code == 422
    assert done.json()["error"]["code"] == "upload_size_mismatch"
    assert await storage.head_object(key) is None
    row = await db_session.get(ProjectFile, UUID(ticket["file_id"]))
    assert row is not None
    await db_session.refresh(row)
    assert row.deleted_at is not None
    assert row.status == "pending"
    # it is gone for good: a retry starts a new intent
    again = await org_a.client.post(f"/api/v1/files/{ticket['file_id']}/complete")
    assert again.status_code == 404


async def test_lone_surrogate_name_is_422_not_500(org_a: FilesOrg) -> None:
    """A lone UTF-16 surrogate is a valid JSON escape but not valid text: rejected as input."""
    body = '{"files": [{"name": "\\ud83cplan.pdf", "size_bytes": 10}]}'
    response = await org_a.client.post(
        _uploads_url(org_a),
        content=body.encode("ascii"),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "body.files.0.name"


async def test_zero_width_characters_are_dropped(org_a: FilesOrg) -> None:
    """A5: zero-width space, word joiner and BOM are dropped everywhere; joiners are dropped at
    the ends but kept between characters (Persian and emoji names); a name that is only a
    zero-width character plus an extension has no name left before the dot."""
    files = [
        intent("﻿Plan​ v2⁠.pdf", 10),
        intent("‍می‌خواهم.pdf‌", 10),
        intent("\U0001f468‍\U0001f469.jpg", 10),
    ]
    response = await org_a.client.post(
        _uploads_url(org_a),
        content=json.dumps({"files": files}, ensure_ascii=True).encode("ascii"),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 201, response.text
    assert [t["name"] for t in response.json()["uploads"]] == [
        "Plan v2.pdf",
        "می‌خواهم.pdf",
        "\U0001f468‍\U0001f469.jpg",
    ]

    (detail,) = _details(await _post(org_a, intent("​.pdf", 10)))
    assert detail["field"] == "body.files.0.name"
    assert detail["code"] == "file_type_not_allowed"
