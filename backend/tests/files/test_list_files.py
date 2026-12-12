"""S1-011 AC4: the project file list (newest first, search, kind filter, cursor pages, unusual
names) through the real route."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.permissions import Role
from tests.factories import add_member, make_user, tenant_context
from tests.files.helpers import FilesOrg, make_ready_file

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def _url(org: FilesOrg) -> str:
    return f"/api/v1/projects/{org.project_id}/files"


async def _names(org: FilesOrg, **params: Any) -> list[str]:
    response = await org.client.get(_url(org), params=params)
    assert response.status_code == 200, response.text
    return [item["name"] for item in response.json()["items"]]


async def _seed(db: AsyncSession, org: FilesOrg, *names: str) -> None:
    """One file per name, each a minute newer than the previous."""
    for i, name in enumerate(names):
        await make_ready_file(
            db, org.ctx, org.project_id, name=name, uploaded_at=T0 + timedelta(minutes=i)
        )


async def test_newest_first_with_row_facts(
    org_a: FilesOrg, db_session: AsyncSession, settings: Settings
) -> None:
    pm = await make_user(db_session, settings, name="Pat Manager")
    await add_member(db_session, org_a.organization_id, pm, Role.PROJECT_MANAGER)
    pm_ctx = await tenant_context(db_session, pm.id, org_a.organization_id)
    await _seed(db_session, org_a, "old.pdf", "middle.png")
    await make_ready_file(
        db_session,
        pm_ctx,
        org_a.project_id,
        name="new.dwg",
        size_bytes=2048,
        uploaded_at=T0 + timedelta(hours=1),
    )
    response = await org_a.client.get(_url(org_a))
    items = response.json()["items"]
    assert [i["name"] for i in items] == ["new.dwg", "middle.png", "old.pdf"]
    newest = items[0]
    assert newest["kind"] == "other"
    assert newest["size_bytes"] == 2048
    assert newest["uploaded_by"] == {"id": str(pm.id), "name": "Pat Manager"}
    assert newest["uploaded_at"].startswith("2026-12-01T13:00:00")
    assert response.json()["next_cursor"] is None


async def test_pending_and_removed_are_not_listed(
    org_a: FilesOrg, db_session: AsyncSession
) -> None:
    await _seed(db_session, org_a, "kept.pdf")
    await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="p.pdf", status="pending")
    removed = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="gone.pdf")
    assert (await org_a.client.delete(f"/api/v1/files/{removed.id}")).status_code == 204
    assert await _names(org_a) == ["kept.pdf"]


async def test_search_by_name(org_a: FilesOrg, db_session: AsyncSession) -> None:
    await _seed(
        db_session, org_a, "Kitchen Plan.pdf", "kitchen-photo.jpg", "Permit.pdf", "100%_done.txt"
    )
    assert await _names(org_a, q="KITCHEN") == ["kitchen-photo.jpg", "Kitchen Plan.pdf"]
    assert await _names(org_a, q="  permit ") == ["Permit.pdf"]
    # LIKE wildcards are literal
    assert await _names(org_a, q="%") == ["100%_done.txt"]
    assert await _names(org_a, q="_") == ["100%_done.txt"]
    assert await _names(org_a, q="nothing") == []


async def test_kind_filter(org_a: FilesOrg, db_session: AsyncSession) -> None:
    await _seed(db_session, org_a, "a.pdf", "b.jpg", "c.zip", "d.HEIC", "e.xlsx")
    assert await _names(org_a, kind="document") == ["e.xlsx", "a.pdf"]
    assert await _names(org_a, kind="image") == ["d.HEIC", "b.jpg"]
    assert await _names(org_a, kind="other") == ["c.zip"]
    assert await _names(org_a, kind="image", q="b") == ["b.jpg"]
    bad = await org_a.client.get(_url(org_a), params={"kind": "video"})
    assert bad.status_code == 422


async def test_cursor_pages(org_a: FilesOrg, db_session: AsyncSession) -> None:
    await _seed(db_session, org_a, *(f"f{i}.pdf" for i in range(5)))
    # two files with the same upload time are still ordered and paged without loss
    await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="twin.pdf", uploaded_at=T0)
    seen: list[str] = []
    cursor = None
    for _ in range(10):
        params: dict[str, Any] = {"limit": 2}
        if cursor:
            params["cursor"] = cursor
        body = (await org_a.client.get(_url(org_a), params=params)).json()
        seen += [item["name"] for item in body["items"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert len(seen) == 6
    assert seen[:4] == ["f4.pdf", "f3.pdf", "f2.pdf", "f1.pdf"]
    assert sorted(seen[4:]) == ["f0.pdf", "twin.pdf"]


@pytest.mark.parametrize(
    "params",
    [
        {"cursor": "not-a-cursor"},
        {"cursor": "WyJ4IiwieSJd"},  # ["x","y"]: right shape, wrong values
        {"limit": 0},
        {"limit": 101},
        {"limit": "ten"},
        {"q": "x" * 201},
        {"folder_id": "nope"},
    ],
)
async def test_bad_query_params_are_422(org_a: FilesOrg, params: dict[str, Any]) -> None:
    response = await org_a.client.get(_url(org_a), params=params)
    assert response.status_code == 422, response.text


async def test_long_and_unicode_names_round_trip(org_a: FilesOrg, db_session: AsyncSession) -> None:
    long_name = "L" * 251 + ".pdf"
    odd = ['Plan "A" <script>alert(1)</script>.pdf', "Ünïcödé 图纸 📐.pdf", "a;b,c=d.pdf"]
    await _seed(db_session, org_a, long_name, *odd)
    names = await _names(org_a)
    assert set(names) == {long_name, *odd}
    assert len(long_name) == 255
    assert await _names(org_a, q="图纸") == ["Ünïcödé 图纸 📐.pdf"]


async def test_unknown_project_is_404(org_a: FilesOrg) -> None:
    response = await org_a.client.get("/api/v1/projects/00000000-0000-7000-8000-000000000000/files")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
