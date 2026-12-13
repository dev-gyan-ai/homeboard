"""S2-013 AC1, AC2, AC5, AC7: the organization-wide estimates list."""

import base64
import json
from decimal import Decimal

import pytest

from app.modules.estimates.listing import service
from app.modules.estimates.listing.schemas import EstimateListFilters
from app.modules.leads import service as leads
from app.modules.projects import service as projects
from tests.estimates.header.kit import ESTIMATES, Crew, insert_estimate


async def _get(crew: Crew, query: str = "", role: str = "owner") -> dict:
    async with await crew.client(role) as c:
        r = await c.get(f"{ESTIMATES}{query}")
    assert r.status_code == 200, r.text
    return r.json()


def _names(body: dict) -> list[str]:
    return [i["name"] for i in body["items"]]


async def test_latest_version_per_chain_newest_first(crew: Crew) -> None:
    lead = await crew.lead()
    v1 = await insert_estimate(
        crew.db, crew.org_id, lead_id=lead, name="Kitchen", status="superseded", is_latest=False
    )
    await insert_estimate(
        crew.db, crew.org_id, lead_id=lead, name="Kitchen", chain_id=v1.chain_id, version=2
    )
    await insert_estimate(crew.db, crew.org_id, lead_id=lead, name="Deck")
    body = await _get(crew)
    assert _names(body) == ["Deck", "Kitchen"]
    assert [i["version"] for i in body["items"]] == [1, 2]
    assert body["total_count"] == 2
    assert body["next_cursor"] is None


async def test_archived_hidden(crew: Crew) -> None:
    from datetime import UTC, datetime

    lead = await crew.lead()
    await insert_estimate(
        crew.db, crew.org_id, lead_id=lead, name="Gone", deleted_at=datetime.now(UTC)
    )
    await insert_estimate(crew.db, crew.org_id, lead_id=lead, name="Here")
    body = await _get(crew)
    assert _names(body) == ["Here"]
    assert body["total_count"] == 1


async def test_owner_names_lead_and_project(crew: Crew) -> None:
    lead, project = await crew.lead("Smith kitchen"), await crew.project("Jones deck")
    await insert_estimate(crew.db, crew.org_id, lead_id=lead, name="A")
    await insert_estimate(crew.db, crew.org_id, project_id=project, name="B")
    body = await _get(crew, "?sort=name&order=asc")
    owners = {i["name"]: i["owner"] for i in body["items"]}
    assert owners["A"] == {
        "type": "lead",
        "id": str(lead),
        "name": "Smith kitchen",
        "archived": False,
    }
    assert owners["B"] == {
        "type": "project",
        "id": str(project),
        "name": "Jones deck",
        "archived": False,
    }


async def test_status_filter_default_and_superseded(crew: Crew) -> None:
    lead = await crew.lead()
    for status in ("draft", "sent", "accepted"):
        await insert_estimate(crew.db, crew.org_id, lead_id=lead, name=status, status=status)
    old = await insert_estimate(
        crew.db, crew.org_id, lead_id=lead, name="old", status="superseded", is_latest=False
    )
    assert old.status == "superseded"
    assert sorted(_names(await _get(crew))) == ["accepted", "draft", "sent"]
    only = await _get(crew, "?status=sent&status=accepted")
    assert sorted(_names(only)) == ["accepted", "sent"]
    withold = await _get(crew, "?status=superseded&status=draft")
    assert sorted(_names(withold)) == ["draft", "old"]


async def test_owner_type_filter(crew: Crew) -> None:
    lead, project = await crew.lead(), await crew.project()
    await insert_estimate(crew.db, crew.org_id, lead_id=lead, name="L")
    await insert_estimate(crew.db, crew.org_id, project_id=project, name="P")
    assert _names(await _get(crew, "?owner_type=lead")) == ["L"]
    assert _names(await _get(crew, "?owner_type=project")) == ["P"]


async def test_search_estimate_lead_and_project_names(crew: Crew) -> None:
    lead, project = await crew.lead("Zebra lead"), await crew.project("Zebra project")
    other = await crew.lead("Plain")
    await insert_estimate(crew.db, crew.org_id, lead_id=other, name="Zebra estimate")
    await insert_estimate(crew.db, crew.org_id, lead_id=lead, name="One")
    await insert_estimate(crew.db, crew.org_id, project_id=project, name="Two")
    await insert_estimate(crew.db, crew.org_id, lead_id=other, name="Unrelated")
    body = await _get(crew, "?q=zebra&sort=name&order=asc")
    assert _names(body) == ["One", "Two", "Zebra estimate"]
    assert body["total_count"] == 3
    assert _names(await _get(crew, "?q=100%25")) == []  # LIKE wildcards are escaped


@pytest.mark.parametrize("sort", ["updated_at", "name", "grand_total"])
@pytest.mark.parametrize("order", ["asc", "desc"])
async def test_sorts_both_directions_with_cursor_complete(
    crew: Crew, sort: str, order: str
) -> None:
    lead = await crew.lead()
    totals = ["5.00", "5.00", "1.50", "9.99", "0.00", "5.00", "3.00"]
    for i, total in enumerate(totals):
        await insert_estimate(
            crew.db, crew.org_id, lead_id=lead, name=f"Est {i % 4}", grand_total=Decimal(total)
        )
    seen: list[str] = []
    cursor = ""
    for _ in range(10):
        body = await _get(crew, f"?sort={sort}&order={order}&limit=2{cursor}")
        seen += [i["id"] for i in body["items"]]
        if body["next_cursor"] is None:
            break
        cursor = f"&cursor={body['next_cursor']}"
    assert len(seen) == len(set(seen)) == 7
    full = await _get(crew, f"?sort={sort}&order={order}&limit=100")
    assert seen == [i["id"] for i in full["items"]]
    if sort == "grand_total":
        values = [Decimal(i["grand_total"]) for i in full["items"]]
        assert values == sorted(values, reverse=order == "desc")
    if sort == "name":
        names = [n.lower() for n in _names(full)]
        assert names == sorted(names, reverse=order == "desc")


async def test_accepted_total_exact(crew: Crew) -> None:
    lead = await crew.lead()
    for i, total in enumerate(["0.10", "0.20"]):
        await insert_estimate(
            crew.db,
            crew.org_id,
            lead_id=lead,
            name=f"A{i}",
            status="accepted",
            grand_total=Decimal(total),
        )
    await insert_estimate(
        crew.db, crew.org_id, lead_id=lead, name="D", grand_total=Decimal("99.00")
    )
    body = await _get(crew, "?limit=1")
    assert len(body["items"]) == 1  # the total covers every page
    assert body["accepted_total"] == "0.30"
    assert body["total_count"] == 3
    assert (await _get(crew, "?status=draft"))["accepted_total"] == "0.00"


async def test_other_org_absent_from_counts_and_total(
    crew: Crew, app, db_session, settings
) -> None:
    from tests.estimates.header.kit import build_crew

    other = await build_crew(app, db_session, settings)
    foreign_lead = await other.lead("Foreign")
    await insert_estimate(
        other.db,
        other.org_id,
        lead_id=foreign_lead,
        name="Foreign",
        status="accepted",
        grand_total=Decimal("500.00"),
    )
    mine = await crew.lead()
    await insert_estimate(
        crew.db, crew.org_id, lead_id=mine, name="Mine", grand_total=Decimal("1.00")
    )
    body = await _get(crew, "?q=foreign")
    assert body["items"] == []
    assert body["total_count"] == 0
    body = await _get(crew)
    assert _names(body) == ["Mine"]
    assert body["total_count"] == 1
    assert body["accepted_total"] == "0.00"


async def test_archived_owner_still_listed_and_marked(crew: Crew) -> None:
    project = await crew.project("Old job")
    lead = await crew.lead("Old lead")
    await insert_estimate(crew.db, crew.org_id, project_id=project, name="P")
    await insert_estimate(crew.db, crew.org_id, lead_id=lead, name="L")
    ctx = await crew.ctx("owner")
    await projects.archive_project(crew.db, ctx, project)
    await leads.archive_lead(crew.db, ctx, lead)
    body = await _get(crew, "?sort=name&order=asc")
    assert [(i["name"], i["owner"]["archived"]) for i in body["items"]] == [
        ("L", True),
        ("P", True),
    ]


async def test_empty_org_lists_nothing(crew: Crew) -> None:
    body = await _get(crew)
    assert body == {"items": [], "next_cursor": None, "total_count": 0, "accepted_total": "0.00"}


def _cursor(values: list) -> str:
    return base64.urlsafe_b64encode(json.dumps(values).encode()).decode().rstrip("=")


@pytest.mark.parametrize(
    "query",
    [
        "?cursor=not-a-cursor",
        "?cursor=" + _cursor(["2026-01-01T00:00:00+00:00"]),
        "?cursor=" + _cursor(["x", "y"]),
        "?cursor=" + _cursor(["2026-13-45T00:00:00+00:00", "00000000-0000-0000-0000-000000000000"]),
        "?sort=grand_total&cursor=" + _cursor(["1e5", "00000000-0000-0000-0000-000000000000"]),
        "?sort=name&cursor=" + _cursor(["a\u0000b", "00000000-0000-0000-0000-000000000000"]),
        "?sort=name&cursor=" + _cursor([5, "00000000-0000-0000-0000-000000000000"]),
        "?q=a%00b",
        "?q=",
        "?q=" + "x" * 101,
        "?limit=0",
        "?limit=101",
        "?limit=abc",
        "?status=bogus",
        "?owner_type=client",
        "?sort=cost_total",
        "?order=up",
    ],
)
async def test_bad_input_is_422(crew: Crew, query: str) -> None:
    async with await crew.client("owner") as c:
        r = await c.get(f"{ESTIMATES}{query}")
    assert r.status_code == 422, (query, r.status_code, r.text)


async def test_service_filters_default() -> None:
    f = EstimateListFilters()
    assert [s.value for s in f.statuses] == ["draft", "sent", "accepted"]
    assert service.MAX_LIMIT == 100


@pytest.mark.parametrize("order", ["asc", "desc"])
async def test_name_sort_non_ascii_walks_pages_at_limit_one(crew: Crew, order: str) -> None:
    """Postgres lower() and Python str.lower() differ for some letters (dotted I, final sigma);
    the cursor must come from the stored lower(name) so no page skips or repeats a row."""
    lead = await crew.lead()
    names = ["İstanbul", "ΟΔΟΣ", "Ödön", "odos", "istanbul", "Zed", "ΣΑΣ"]
    for name in names:
        await insert_estimate(crew.db, crew.org_id, lead_id=lead, name=name)
    seen: list[str] = []
    cursor = ""
    for _ in range(len(names) + 2):
        body = await _get(crew, f"?sort=name&order={order}&limit=1{cursor}")
        seen += [i["id"] for i in body["items"]]
        if body["next_cursor"] is None:
            break
        cursor = f"&cursor={body['next_cursor']}"
    full = await _get(crew, f"?sort=name&order={order}&limit=100")
    assert len(seen) == len(set(seen)) == len(names)
    assert seen == [i["id"] for i in full["items"]]
