"""S1-003 AC4: the filterable, searchable, sortable, paginated lead list and its totals."""

from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.pagination import encode_cursor
from app.core.permissions import Role
from app.modules.auth.schemas import UserOut
from app.modules.leads import service as leads
from app.modules.leads.options import LeadStatus
from app.modules.leads.schemas import LeadStatusChangeIn
from tests.helpers.client import ApiClient
from tests.leads.leadkit import LEADS, Org, client_for, contact, lead, member, new_org

Z = "00000000-0000-0000-0000-000000000000"


@dataclass
class Book:
    org: Org
    pm: UserOut
    ids: dict[str, str]  # key -> lead id


async def _book(db: AsyncSession, settings: Settings) -> Book:
    """Five leads:

    | key   | status      | source    | type     | value   | sale date  | sales | contact
    | smith | new         | referral  | kitchen  | 0.10    | 2027-01-10 | owner | Alice Smith
    | jones | contacted   | home_show | bath     | 0.20    | -          | pm    | Bob Jones
    | won   | won         | referral  | addition | 1000.00 | 2027-05-01 | -     | Carol Won
    | lost  | lost        | online_ad | roofing  | -       | 2026-12-31 | owner | Dan Lost
    | pct   | estimating  | other     | remodel  | 5.55    | -          | -     | Eve Percent
    """
    org = await new_org(db, settings)
    pm, _ = await member(db, settings, org, Role.PROJECT_MANAGER, name="Paula PM")
    specs: list[tuple[str, dict[str, Any], str, str | None, LeadStatus]] = [
        (
            "smith",
            dict(
                title="Smith kitchen",
                source="referral",
                project_type="kitchen",
                estimated_value="0.10",
                projected_sale_date=date(2027, 1, 10),
                salesperson_user_id=org.owner.id,
                address="1 Oak St",
            ),
            "Alice Smith",
            "alice@example.com",
            LeadStatus.NEW,
        ),
        (
            "jones",
            dict(
                title="Jones bath",
                source="home_show",
                project_type="bath",
                estimated_value="0.20",
                salesperson_user_id=pm.id,
                address="22 Elm Ave",
            ),
            "Bob Jones",
            "bob@buildco.example.com",
            LeadStatus.CONTACTED,
        ),
        (
            "won",
            dict(
                title="Garage addition",
                source="referral",
                project_type="addition",
                estimated_value="1000",
                projected_sale_date=date(2027, 5, 1),
            ),
            "Carol Won",
            None,
            LeadStatus.WON,
        ),
        (
            "lost",
            dict(
                title="Roof repair",
                source="online_ad",
                project_type="roofing",
                projected_sale_date=date(2026, 12, 31),
                salesperson_user_id=org.owner.id,
            ),
            "Dan Lost",
            None,
            LeadStatus.LOST,
        ),
        (
            "pct",
            dict(
                title="Estimate 100%_done",
                source="other",
                project_type="remodel",
                estimated_value="5.55",
            ),
            "Eve Percent",
            None,
            LeadStatus.ESTIMATING,
        ),
    ]
    ids: dict[str, str] = {}
    for key, fields, contact_name, email, status in specs:
        cid = await contact(db, org.ctx, contact_name, email=email)
        out = await lead(db, org.ctx, contact_id=cid, **fields)
        if status is not LeadStatus.NEW:
            await leads.change_status(db, org.ctx, out.id, LeadStatusChangeIn(status=status))
        ids[key] = str(out.id)
    return Book(org=org, pm=pm, ids=ids)


async def _keys(c: ApiClient, book: Book, **params: Any) -> list[str]:
    response = await c.get(LEADS, params=params)
    assert response.status_code == 200, response.text
    by_id = {v: k for k, v in book.ids.items()}
    return [by_id[item["id"]] for item in response.json()["items"]]


async def test_each_filter_alone_and_combined(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    book = await _book(db_session, settings)
    async with await client_for(app, db_session, book.org.owner.id, book.org.id) as c:

        async def keys(**params: Any) -> set[str]:
            return set(await _keys(c, book, **params))

        assert await keys() == {"smith", "jones", "won", "lost", "pct"}
        assert await keys(status="new") == {"smith"}
        assert await keys(status=["new", "contacted"]) == {"smith", "jones"}
        assert await keys(status=["won", "lost"]) == {"won", "lost"}
        assert await keys(source="referral") == {"smith", "won"}
        assert await keys(salesperson_id=str(book.pm.id)) == {"jones"}
        assert await keys(salesperson_id=str(book.org.owner.id)) == {"smith", "lost"}
        assert await keys(project_type="bath") == {"jones"}
        assert await keys(status=["new", "won"], source="referral") == {"smith", "won"}
        assert await keys(status=["new", "won"], source="referral", project_type="kitchen") == {
            "smith"
        }
        assert await keys(source="referral", salesperson_id=str(book.pm.id)) == set()


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("smith", {"smith"}),  # title (and contact name)
        ("SMITH", {"smith"}),  # case-insensitive
        ("oak st", {"smith"}),  # address
        ("elm", {"jones"}),  # address
        ("Bob", {"jones"}),  # contact name only
        ("buildco.example", {"jones"}),  # contact email only
        ("carol", {"won"}),  # contact name only
        ("%", {"pct"}),  # LIKE wildcards are literal
        ("_", {"pct"}),
        ("100%_", {"pct"}),
        ("zzz", set()),
        ("   ", {"smith", "jones", "won", "lost", "pct"}),  # blank: no search
    ],
)
async def test_search(
    app: FastAPI, db_session: AsyncSession, settings: Settings, q: str, expected: set[str]
) -> None:
    book = await _book(db_session, settings)
    async with await client_for(app, db_session, book.org.owner.id, book.org.id) as c:
        assert set(await _keys(c, book, q=q)) == expected


@pytest.mark.parametrize(
    ("sort", "order", "expected"),
    [
        ("estimated_value", "desc", ["won", "pct", "jones", "smith", "lost"]),
        ("estimated_value", "asc", ["lost", "smith", "jones", "pct", "won"]),
        ("projected_sale_date", "desc", ["won", "smith", "lost", "*", "*"]),
        ("projected_sale_date", "asc", ["*", "*", "lost", "smith", "won"]),
    ],
)
async def test_sort_with_nulls(
    app: FastAPI,
    db_session: AsyncSession,
    settings: Settings,
    sort: str,
    order: str,
    expected: list[str],
) -> None:
    """Leads without a value come last on desc and first on asc; ties break on id."""
    book = await _book(db_session, settings)
    async with await client_for(app, db_session, book.org.owner.id, book.org.id) as c:
        got = await _keys(c, book, sort=sort, order=order)
    assert [g if e != "*" else "*" for g, e in zip(got, expected, strict=True)] == expected
    nulls = [g for g, e in zip(got, expected, strict=True) if e == "*"]
    if not nulls:  # estimated value: the one null ("lost") is placed explicitly above
        return
    assert set(nulls) == {"jones", "pct"}  # two nulls: their order breaks on id
    null_ids = [book.ids[k] for k in nulls]
    assert null_ids == sorted(null_ids, reverse=order == "desc")


@pytest.mark.parametrize("order", ["asc", "desc"])
async def test_sort_by_created_at(
    app: FastAPI, db_session: AsyncSession, settings: Settings, order: str
) -> None:
    book = await _book(db_session, settings)
    async with await client_for(app, db_session, book.org.owner.id, book.org.id) as c:
        items = (await c.get(LEADS, params={"sort": "created_at", "order": order})).json()["items"]
        default = (await c.get(LEADS)).json()["items"]
    keys = [(item["created_at"], item["id"]) for item in items]
    assert keys == sorted(keys, reverse=order == "desc")
    if order == "desc":
        assert [i["id"] for i in default] == [i["id"] for i in items]


@pytest.mark.parametrize(
    ("sort", "order"),
    [
        (sort, order)
        for sort in ("created_at", "estimated_value", "projected_sale_date")
        for order in ("asc", "desc")
    ],
)
async def test_cursor_pages_are_complete_without_duplicates(
    app: FastAPI, db_session: AsyncSession, settings: Settings, sort: str, order: str
) -> None:
    book = await _book(db_session, settings)
    async with await client_for(app, db_session, book.org.owner.id, book.org.id) as c:
        full = await c.get(LEADS, params={"sort": sort, "order": order, "limit": 100})
        expected = [i["id"] for i in full.json()["items"]]
        seen: list[str] = []
        cursor: str | None = None
        pages = 0
        while True:
            params: dict[str, Any] = {"sort": sort, "order": order, "limit": 2}
            if cursor:
                params["cursor"] = cursor
            page = (await c.get(LEADS, params=params)).json()
            pages += 1
            seen += [i["id"] for i in page["items"]]
            assert page["total_count"] == 5  # totals cover all pages, on every page
            assert page["estimated_value_total"] == "1005.85"
            cursor = page["next_cursor"]
            if cursor is None:
                break
    assert seen == expected
    assert len(set(seen)) == 5
    assert pages == 3


async def test_totals_cover_filtered_leads_and_open_excludes_won_and_lost(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    book = await _book(db_session, settings)
    async with await client_for(app, db_session, book.org.owner.id, book.org.id) as c:
        everything = (await c.get(LEADS, params={"limit": 1})).json()
        new_and_contacted = (await c.get(LEADS, params={"status": ["new", "contacted"]})).json()
        closed = (await c.get(LEADS, params={"status": ["won", "lost"]})).json()
        nothing = (await c.get(LEADS, params={"q": "zzz"})).json()
    assert len(everything["items"]) == 1
    assert everything["total_count"] == 5
    assert everything["estimated_value_total"] == "1005.85"
    assert everything["open_estimated_value_total"] == "5.85"
    # 0.10 + 0.20 is exactly 0.30 (summed as NUMERIC, returned as a string).
    assert new_and_contacted["estimated_value_total"] == "0.30"
    assert new_and_contacted["open_estimated_value_total"] == "0.30"
    assert closed["total_count"] == 2
    assert closed["estimated_value_total"] == "1000.00"
    assert closed["open_estimated_value_total"] == "0.00"
    assert nothing == {
        "items": [],
        "next_cursor": None,
        "total_count": 0,
        "estimated_value_total": "0.00",
        "open_estimated_value_total": "0.00",
    }


async def test_list_item_shape(app: FastAPI, db_session: AsyncSession, settings: Settings) -> None:
    book = await _book(db_session, settings)
    async with await client_for(app, db_session, book.org.owner.id, book.org.id) as c:
        items = (await c.get(LEADS, params={"q": "smith"})).json()["items"]
    (item,) = items
    assert item["title"] == "Smith kitchen"
    assert item["status"] == "new"
    assert item["estimated_value"] == "0.10"
    assert item["salesperson"]["display_name"] == "Owner One"
    assert item["primary_contact"]["display_name"] == "Alice Smith"
    assert item["primary_contact"]["email"] == "alice@example.com"
    assert item["primary_contact"]["is_primary"] is True
    assert item["is_unseen"] is False
    assert set(item) == {
        "id",
        "title",
        "status",
        "source",
        "project_type",
        "address",
        "estimated_value",
        "confidence",
        "projected_sale_date",
        "salesperson",
        "primary_contact",
        "is_unseen",
        "possible_spam",
        "created_at",
    }


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"status": "bogus"}, "query.status.0"),
        ({"source": "billboard"}, "query.source"),
        ({"project_type": "garage"}, "query.project_type"),
        ({"salesperson_id": "not-a-uuid"}, "query.salesperson_id"),
        ({"sort": "title"}, "query.sort"),
        ({"order": "sideways"}, "query.order"),
        ({"q": "x" * 101}, "query.q"),
        ({"q": "nul\x00byte"}, "query.q"),
        ({"limit": 0}, "query.limit"),
        ({"limit": 101}, "query.limit"),
        ({"limit": "1e3"}, "query.limit"),
        ({"cursor": "x" * 501}, "query.cursor"),
    ],
)
async def test_bad_query_params_are_422(
    app: FastAPI,
    db_session: AsyncSession,
    settings: Settings,
    params: dict[str, Any],
    field: str,
) -> None:
    org = await new_org(db_session, settings)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        response = await c.get(LEADS, params=params)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["details"][0]["field"] == field


@pytest.mark.parametrize(
    ("sort", "cursor_values"),
    [
        ("created_at", ["not a date", "00000000-0000-0000-0000-000000000000"]),
        ("created_at", ["2026-12-12T10:00:00", "00000000-0000-0000-0000-000000000000"]),
        ("estimated_value", ["1e999999", "00000000-0000-0000-0000-000000000000"]),
        ("estimated_value", ["NaN", "00000000-0000-0000-0000-000000000000"]),
        ("estimated_value", ["9" * 40, "00000000-0000-0000-0000-000000000000"]),
        ("projected_sale_date", ["2027-02-30", "00000000-0000-0000-0000-000000000000"]),
        ("created_at", ["2026-12-12T10:00:00+00:00", "not-a-uuid"]),
        ("estimated_value", [5, "00000000-0000-0000-0000-000000000000"]),
        ("estimated_value", ["1.00", None]),
        # Review round 1 (B1): values Python accepts but asyncpg or Postgres would reject at
        # execute time (a 500 before the fix), plus formats the server never writes.
        ("created_at", ["0001-01-01T00:00:00+05:00", Z]),
        ("created_at", ["9999-12-31T23:59:59-05:00", Z]),
        ("created_at", ["2026-12-12T10:00:00+01:00", Z]),
        ("created_at", ["2026-12-12 10:00:00+00:00", Z]),
        ("created_at", ["2026-12-12T10:00:00Z", Z]),
        ("estimated_value", ["1E-100000", Z]),
        ("estimated_value", ["0E-100000", Z]),
        ("estimated_value", ["1E-20", Z]),
        ("estimated_value", ["999999999999.999", Z]),
        ("estimated_value", ["1000000000000.00", Z]),
        ("estimated_value", ["NaN", Z]),
        ("estimated_value", ["-NaN", Z]),
        ("estimated_value", ["sNaN", Z]),
        ("estimated_value", ["Infinity", Z]),
        ("estimated_value", ["-Infinity", Z]),
        ("estimated_value", ["10", Z]),
        ("estimated_value", ["10.5", Z]),
        ("estimated_value", [" 10.00", Z]),
        ("estimated_value", ["\u0661\u0660.00", Z]),
        ("projected_sale_date", ["20270101", Z]),
        ("projected_sale_date", ["2027-W01-1", Z]),
    ],
)
async def test_bad_cursor_is_422(
    app: FastAPI,
    db_session: AsyncSession,
    settings: Settings,
    sort: str,
    cursor_values: list[Any],
) -> None:
    org = await new_org(db_session, settings)
    await lead(db_session, org.ctx, estimated_value="10.00")
    cursor = encode_cursor(cursor_values)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        responses = [
            await c.get(LEADS, params={"sort": sort, "order": order, "cursor": cursor})
            for order in ("desc", "asc")
        ]
        garbage = await c.get(LEADS, params={"cursor": "!!!"})
    for response in responses:
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "invalid_cursor"
    assert garbage.status_code == 422


@pytest.mark.parametrize(
    ("sort", "raw"),
    [
        ("estimated_value", "-1"),  # the null sentinel
        ("estimated_value", "0.00"),
        ("estimated_value", "999999999999.99"),
        ("projected_sale_date", "0001-01-01"),  # the null sentinel
        ("projected_sale_date", "9999-12-31"),
        ("created_at", "2026-12-12T10:00:00+00:00"),
        ("created_at", "2026-12-12T10:00:00.123456+00:00"),
        ("created_at", "0001-01-01T00:00:00+00:00"),
        ("created_at", "9998-12-31T23:59:59.999999+00:00"),
    ],
)
async def test_cursor_formats_the_server_writes_are_accepted(
    app: FastAPI, db_session: AsyncSession, settings: Settings, sort: str, raw: str
) -> None:
    org = await new_org(db_session, settings)
    await lead(db_session, org.ctx, estimated_value="10.00")
    cursor = encode_cursor([raw, Z])
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        for order in ("desc", "asc"):
            response = await c.get(LEADS, params={"sort": sort, "order": order, "cursor": cursor})
            assert response.status_code == 200, response.text


async def test_totals_above_one_value_bound(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """Review B2: two maximum-value leads sum past $1T; the totals stay exact 2-decimal strings
    and the list still loads (a 500 before the fix)."""
    org = await new_org(db_session, settings)
    for _ in range(2):
        await lead(db_session, org.ctx, estimated_value="999999999999.99")
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        response = await c.get(LEADS)
    assert response.status_code == 200, response.text
    page = response.json()
    assert page["total_count"] == 2
    assert page["estimated_value_total"] == "1999999999999.98"
    assert page["open_estimated_value_total"] == "1999999999999.98"
    assert [i["estimated_value"] for i in page["items"]] == ["999999999999.99"] * 2


async def test_valid_foreign_looking_cursor_is_only_a_bound(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """A cursor holding another org's id is a sort bound inside A's scoped query, nothing more."""
    a = await new_org(db_session, settings)
    b = await new_org(db_session, settings)
    a_lead = await lead(db_session, a.ctx, estimated_value="10.00")
    b_lead = await lead(db_session, b.ctx, estimated_value="20.00")
    cursor = encode_cursor(["20.00", b_lead.id])
    async with await client_for(app, db_session, a.owner.id, a.id) as c:
        page = (
            await c.get(
                LEADS, params={"sort": "estimated_value", "order": "desc", "cursor": cursor}
            )
        ).json()
    assert [i["id"] for i in page["items"]] == [str(a_lead.id)]
    assert str(b_lead.id) not in str(page)


async def test_service_list_by_status(db_session: AsyncSession, settings: Settings) -> None:
    book = await _book(db_session, settings)
    from app.modules.leads.schemas import LeadFilters

    page = await leads.list_leads(
        db_session, book.org.ctx, LeadFilters(statuses=[LeadStatus.WON, LeadStatus.LOST]), limit=1
    )
    assert page.total_count == 2
    assert len(page.items) == 1
    assert page.next_cursor is not None
    rest = await leads.list_leads(
        db_session,
        book.org.ctx,
        LeadFilters(statuses=[LeadStatus.WON, LeadStatus.LOST]),
        cursor=page.next_cursor,
    )
    assert {str(page.items[0].id), str(rest.items[0].id)} == {book.ids["won"], book.ids["lost"]}
    assert UUID(book.ids["won"]) in {page.items[0].id, rest.items[0].id}
