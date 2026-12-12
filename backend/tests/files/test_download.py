"""S1-011 AC5: short-lived signed links, safe dispositions and download names."""

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, unquote, urlsplit

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage
from tests.files.helpers import PDF_BYTES, FilesOrg, make_ready_file, upload_file


def _query(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


async def _link(org: FilesOrg, file_id: str, **params: object) -> dict[str, str]:
    response = await org.client.get(f"/api/v1/files/{file_id}/download-link", params=params)
    assert response.status_code == 200, response.text
    body: dict[str, str] = response.json()
    return body


async def test_link_short_lived_and_disposition(org_a: FilesOrg) -> None:
    out = await upload_file(org_a.client, org_a.project_id, "Ünïcödé plan.pdf", PDF_BYTES)
    before = datetime.now(UTC)
    link = await _link(org_a, out["id"])
    query = _query(link["url"])
    assert int(query["X-Amz-Expires"]) <= 300
    expires_at = datetime.fromisoformat(link["expires_at"])
    assert before < expires_at <= before + timedelta(seconds=301)
    disposition = query["response-content-disposition"]
    assert disposition.startswith("attachment;")
    assert "filename*=UTF-8''" in disposition
    assert unquote(disposition.split("filename*=UTF-8''")[1]) == "Ünïcödé plan.pdf"
    assert 'filename="Unicode plan.pdf"' in disposition
    assert query["response-content-type"] == "application/pdf"

    async with httpx.AsyncClient() as browser:
        fetched = await browser.get(link["url"])
    assert fetched.status_code == 200
    assert fetched.content == PDF_BYTES
    assert fetched.headers["content-disposition"] == disposition
    assert fetched.headers["content-type"] == "application/pdf"


async def test_inline_only_for_pdf_and_safe_images(org_a: FilesOrg) -> None:
    pdf = await upload_file(org_a.client, org_a.project_id, "plans.pdf", PDF_BYTES)
    q = _query((await _link(org_a, pdf["id"], inline="true"))["url"])
    assert q["response-content-disposition"].startswith("inline;")
    assert q["response-content-type"] == "application/pdf"


@pytest.mark.parametrize("name", ["notes.txt", "list.csv", "plan.docx", "photo.heic", "a.dwg"])
async def test_html_never_inline(org_a: FilesOrg, db_session: AsyncSession, name: str) -> None:
    """Text, CSV, Office, HEIC and anything else download as an opaque attachment even when
    `inline=true`, so nothing can render as a page on the storage origin."""
    row = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name=name)
    q = _query((await _link(org_a, str(row.id), inline="true"))["url"])
    assert q["response-content-disposition"].startswith("attachment;")
    assert q["response-content-type"] == "application/octet-stream"


async def test_download_name_gets_the_extension(org_a: FilesOrg, db_session: AsyncSession) -> None:
    row = await make_ready_file(db_session, org_a.ctx, org_a.project_id, name="plans.pdf")
    renamed = await org_a.client.patch(f"/api/v1/files/{row.id}", json={"name": "Final plans"})
    assert renamed.status_code == 200
    q = _query((await _link(org_a, str(row.id)))["url"])
    assert 'filename="Final plans.pdf"' in q["response-content-disposition"]
    upper = await org_a.client.patch(f"/api/v1/files/{row.id}", json={"name": "FINAL.PDF"})
    assert upper.status_code == 200
    q = _query((await _link(org_a, str(row.id)))["url"])
    assert 'filename="FINAL.PDF"' in q["response-content-disposition"]


async def test_never_a_permanent_public_address(org_a: FilesOrg) -> None:
    """The object itself is private: without a signature the store refuses it."""
    out = await upload_file(org_a.client, org_a.project_id, "plans.pdf", PDF_BYTES)
    link = await _link(org_a, out["id"])
    parts = urlsplit(link["url"])
    async with httpx.AsyncClient() as browser:
        bare = await browser.get(f"{parts.scheme}://{parts.netloc}{parts.path}")
    assert bare.status_code == 403


# --- content_disposition (unit) ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "ascii_part", "encoded_part"),
    [
        ("plans.pdf", 'filename="plans.pdf"', "filename*=UTF-8''plans.pdf"),
        (
            'a "quoted" name.pdf',
            'filename="a _quoted_ name.pdf"',
            "filename*=UTF-8''a%20%22quoted%22%20name.pdf",
        ),
        (
            "x\r\nSet-Cookie: a=b.pdf",
            'filename="xSet-Cookie: a=b.pdf"',
            "filename*=UTF-8''xSet-Cookie%3A%20a%3Db.pdf",
        ),
        ("图纸.pdf", 'filename=".pdf"', "filename*=UTF-8''%E5%9B%BE%E7%BA%B8.pdf"),
        ("图纸", 'filename="download"', "filename*=UTF-8''%E5%9B%BE%E7%BA%B8"),
        (
            "semi;colon\\back.pdf",
            'filename="semi_colon_back.pdf"',
            "filename*=UTF-8''semi%3Bcolon%5Cback.pdf",
        ),
    ],
)
def test_content_disposition_is_header_safe(name: str, ascii_part: str, encoded_part: str) -> None:
    value = storage.content_disposition(name, inline=False)
    assert value == f"attachment; {ascii_part}; {encoded_part}"
    assert "\r" not in value
    assert "\n" not in value
    assert value.isascii()
