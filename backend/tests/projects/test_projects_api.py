"""S1-008 AC1, AC3, AC5, AC6, AC7 through the real routes (and input edge cases: 4xx, never 500)."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update

from app.core.pagination import encode_cursor
from app.modules.audit.models import AuditLog
from app.modules.projects import service
from app.modules.projects.models import Project, ProjectStatus
from tests.projects.conftest import PROJECTS, Crew


def _detail_fields(body: dict[str, Any]) -> list[str]:
    return [d["field"] for d in body["error"]["details"] or []]


# --- AC1 ----------------------------------------------------------------------------------------


async def test_create_minimal_and_full(crew: Crew) -> None:
    async with await crew.client("project_manager") as c:
        minimal = await c.post(PROJECTS, json={"name": "  Smith deck  "})
        full = await c.post(
            PROJECTS,
            json={
                "name": "Jones addition",
                "number": "JA-1",
                "address": {
                    "street": "12 Oak Ave",
                    "city": "Austin",
                    "state": "TX",
                    "postal_code": "78701",
                },
                "contract_type": "cost_plus",
                "contract_value": "250000.5",
                "start_date": "2027-01-04",
                "projected_completion_date": "2027-06-30",
            },
        )
        listed = await c.get(PROJECTS)
    assert minimal.status_code == 201, minimal.text
    body = minimal.json()
    assert body["name"] == "Smith deck"
    assert body["number"] == "P-0001"
    assert body["status"] == "pre_construction"
    assert body["address"] == {"street": None, "city": None, "state": None, "postal_code": None}
    assert body["contract_type"] is None
    assert body["contract_value"] is None  # PM may see money: the key is present
    assert body["start_date"] is None
    assert body["projected_completion_date"] is None
    assert [p["name"] for p in body["people"]["team"]] == ["Pat Manager"]
    assert body["people"]["client_names"] == []

    assert full.status_code == 201, full.text
    f = full.json()
    assert f["number"] == "JA-1"
    assert f["address"]["city"] == "Austin"
    assert f["contract_type"] == "cost_plus"
    assert f["contract_value"] == "250000.50"
    assert f["start_date"] == "2027-01-04"
    assert f["projected_completion_date"] == "2027-06-30"
    assert f["status"] == "pre_construction"

    assert listed.status_code == 200
    assert {p["id"] for p in listed.json()["items"]} == {body["id"], f["id"]}


# --- AC3 ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "code"),
    [
        ("1000.005", "money_too_precise"),
        ("-1", "money_negative"),
        (1000.5, "money_invalid"),  # a JSON number, not a string
        (1000, "money_invalid"),
        ("1e5", "money_invalid"),
        ("9999999999999", "money_invalid"),  # 13 integer digits
        ("\u0661\u0660\u0660", "money_invalid"),  # non-ASCII (Arabic-Indic) digits
        ("", "money_invalid"),
        (True, "money_invalid"),
    ],
)
async def test_contract_value_rules(crew: Crew, value: object, code: str) -> None:
    async with await crew.client("owner") as c:
        response = await c.post(PROJECTS, json={"name": "X", "contract_value": value})
    assert response.status_code == 422, response.text
    details = response.json()["error"]["details"]
    assert [(d["field"], d["code"]) for d in details] == [("body.contract_value", code)]


async def test_contract_value_returned_with_two_decimals(crew: Crew) -> None:
    async with await crew.client("owner") as c:
        created = await c.post(PROJECTS, json={"name": "X", "contract_value": "1000"})
        largest = await c.post(PROJECTS, json={"name": "Y", "contract_value": "999999999999.99"})
        zero = await c.post(PROJECTS, json={"name": "Z", "contract_value": "0"})
    assert created.json()["contract_value"] == "1000.00"
    assert largest.json()["contract_value"] == "999999999999.99"
    assert zero.json()["contract_value"] == "0.00"
    stored = await crew.db.scalar(
        select(Project.contract_value).where(Project.id == created.json()["id"])
    )
    assert str(stored) == "1000.00"


async def test_completion_before_start_422(crew: Crew) -> None:
    async with await crew.client("owner") as c:
        response = await c.post(
            PROJECTS,
            json={
                "name": "X",
                "start_date": "2027-03-01",
                "projected_completion_date": "2027-02-28",
            },
        )
        same_day = await c.post(
            PROJECTS,
            json={
                "name": "Y",
                "start_date": "2027-03-01",
                "projected_completion_date": "2027-03-01",
            },
        )
        project_id = same_day.json()["id"]
        # PATCH: only the completion sent, compared with the stored start date.
        patched = await c.patch(
            f"{PROJECTS}/{project_id}", json={"projected_completion_date": "2027-01-01"}
        )
        patched_start = await c.patch(f"{PROJECTS}/{project_id}", json={"start_date": "2027-04-01"})
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "body.projected_completion_date"
    assert response.json()["error"]["details"][0]["code"] == "completion_before_start"
    assert same_day.status_code == 201
    for bad in (patched, patched_start):
        assert bad.status_code == 422, bad.text
        assert _detail_fields(bad.json()) == ["body.projected_completion_date"]
        assert bad.json()["error"]["details"][0]["code"] == "completion_before_start"


@pytest.mark.parametrize(
    "name", ["", "   ", "x" * 121, None, 12, "bad\x00name", "tab\tname"], ids=repr
)
async def test_name_empty_and_121_chars_422(crew: Crew, name: object) -> None:
    async with await crew.client("owner") as c:
        response = await c.post(PROJECTS, json={"name": name})
    assert response.status_code == 422, response.text
    assert _detail_fields(response.json()) == ["body.name"]


async def test_name_120_chars_ok(crew: Crew) -> None:
    async with await crew.client("owner") as c:
        response = await c.post(PROJECTS, json={"name": "é" * 120})
    assert response.status_code == 201
    assert response.json()["name"] == "é" * 120


@pytest.mark.parametrize(
    "body",
    [
        {"name": "X", "number": "x" * 21},
        {"name": "X", "number": "P#1"},
        {"name": "X", "number": "P\x001"},
        {"name": "X", "contract_type": "time_and_materials"},
        {"name": "X", "start_date": "2027-02-30"},
        {"name": "X", "start_date": "not a date"},
        {"name": "X", "address": {"street": "s" * 201}},
        {"name": "X", "address": {"postal_code": "1" * 21}},
        {"name": "X", "address": {"city": "Ci\x00ty"}},
        {"name": "X", "address": "12 Oak"},
        {"name": ["X"]},
    ],
)
async def test_bad_inputs_are_422_not_500(crew: Crew, body: dict[str, Any]) -> None:
    async with await crew.client("owner") as c:
        response = await c.post(PROJECTS, json=body)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_error"


BIDI_CONTROLS = [chr(c) for c in (*range(0x202A, 0x202F), *range(0x2066, 0x206A))]


@pytest.mark.parametrize("char", BIDI_CONTROLS, ids=lambda c: f"U+{ord(c):04X}")
async def test_bidi_controls_rejected(crew: Crew, char: str) -> None:
    """Bidi override and isolate controls are rejected like other control characters (A4)."""
    project = await crew.create()
    text = f"Smith{char}moc.liame"
    cases: list[tuple[dict[str, Any], str]] = [
        ({"name": text}, "body.name"),
        ({"name": "X", "number": f"P{char}1"}, "body.number"),
        ({"name": "X", "address": {"street": text}}, "body.address.street"),
        ({"name": "X", "address": {"city": text}}, "body.address.city"),
        ({"name": "X", "address": {"state": text}}, "body.address.state"),
        ({"name": "X", "address": {"postal_code": f"7{char}1"}}, "body.address.postal_code"),
    ]
    async with await crew.client("owner") as c:
        created = [await c.post(PROJECTS, json=body) for body, _ in cases]
        patched = [await c.patch(f"{PROJECTS}/{project.id}", json=body) for body, _ in cases]
        searched = await c.get(PROJECTS, params={"q": text})
    for (_, field), response in zip(cases, created, strict=True):
        assert response.status_code == 422, response.text
        assert _detail_fields(response.json()) == [field]
    for (_, field), response in zip(cases, patched, strict=True):
        assert response.status_code == 422, response.text
        assert _detail_fields(response.json()) == [field]
    assert searched.status_code == 422
    assert _detail_fields(searched.json()) == ["query.q"]
    async with await crew.client("owner") as c:
        names = [p["name"] for p in (await c.get(PROJECTS)).json()["items"]]
    assert names == ["Kitchen remodel"]  # nothing was saved


async def test_blank_address_parts_stored_as_null(crew: Crew) -> None:
    async with await crew.client("owner") as c:
        response = await c.post(
            PROJECTS,
            json={"name": "X", "number": "  ", "address": {"street": "  ", "city": "Waco "}},
        )
    assert response.status_code == 201
    assert response.json()["number"] == "P-0001"  # blank number: auto
    assert response.json()["address"] == {
        "street": None,
        "city": "Waco",
        "state": None,
        "postal_code": None,
    }


async def test_update_fields_and_patch_semantics(crew: Crew) -> None:
    project = await crew.create(
        name="Old", address={"street": "1 A St", "city": "Austin"}, contract_type="fixed_price"
    )
    async with await crew.client("owner") as c:
        response = await c.patch(
            f"{PROJECTS}/{project.id}",
            json={"name": "New", "start_date": "2027-01-01", "contract_type": None},
        )
        cleared = await c.patch(f"{PROJECTS}/{project.id}", json={"address": None})
        null_name = await c.patch(f"{PROJECTS}/{project.id}", json={"name": None})
        blank_number = await c.patch(f"{PROJECTS}/{project.id}", json={"number": " "})
        renumbered = await c.patch(f"{PROJECTS}/{project.id}", json={"number": "K-7"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == "New"
    assert body["start_date"] == "2027-01-01"
    assert body["contract_type"] is None
    assert body["address"]["city"] == "Austin"  # not sent: unchanged
    assert cleared.json()["address"] == {
        "street": None,
        "city": None,
        "state": None,
        "postal_code": None,
    }
    assert null_name.status_code == 422
    assert _detail_fields(null_name.json()) == ["body.name"]
    assert blank_number.status_code == 422
    assert _detail_fields(blank_number.json()) == ["body.number"]
    assert renumbered.json()["number"] == "K-7"


# --- AC5 ----------------------------------------------------------------------------------------


async def _make_statuses(crew: Crew) -> dict[ProjectStatus, str]:
    ctx = await crew.ctx("owner")
    ids: dict[ProjectStatus, str] = {}
    for status in ProjectStatus:
        project = await crew.create(name=f"{status.value} job")
        if status is not ProjectStatus.PRE_CONSTRUCTION:
            await service.change_status(crew.db, ctx, project.id, status)
        ids[status] = str(project.id)
    return ids


async def test_list_default_excludes_closed(crew: Crew) -> None:
    ids = await _make_statuses(crew)
    async with await crew.client("owner") as c:
        response = await c.get(PROJECTS)
    assert response.status_code == 200
    listed = {p["id"] for p in response.json()["items"]}
    assert listed == {ids[s] for s in ProjectStatus if s is not ProjectStatus.CLOSED}
    item = response.json()["items"][0]
    assert {"name", "number", "address", "status", "contract_value", "people"} <= set(item)


async def test_status_filter(crew: Crew) -> None:
    ids = await _make_statuses(crew)
    async with await crew.client("owner") as c:
        closed = await c.get(PROJECTS, params={"status": "closed"})
        two = await c.get(PROJECTS, params=[("status", "warranty"), ("status", "in_progress")])
        everything = await c.get(PROJECTS, params=[("status", s.value) for s in ProjectStatus])
        bad = await c.get(PROJECTS, params={"status": "archived"})
    assert [p["id"] for p in closed.json()["items"]] == [ids[ProjectStatus.CLOSED]]
    assert {p["id"] for p in two.json()["items"]} == {
        ids[ProjectStatus.WARRANTY],
        ids[ProjectStatus.IN_PROGRESS],
    }
    assert len(everything.json()["items"]) == 4
    assert bad.status_code == 422


async def test_search_name_number_address(crew: Crew) -> None:
    a = await crew.create(name="Garcia Kitchen", address={"street": "5 Elm St", "city": "Dallas"})
    b = await crew.create(name="Basement", number="ZX-900", address={"postal_code": "73301"})
    c_ = await crew.create(name="100%_done", address={"state": "Texas"})
    async with await crew.client("owner") as c:

        async def ids(q: str) -> set[str]:
            response = await c.get(PROJECTS, params={"q": q})
            assert response.status_code == 200, response.text
            return {p["id"] for p in response.json()["items"]}

        assert await ids("garcia") == {str(a.id)}
        assert await ids("ELM st") == {str(a.id)}
        assert await ids("dallas") == {str(a.id)}
        assert await ids("zx-9") == {str(b.id)}
        assert await ids("73301") == {str(b.id)}
        assert await ids("texas") == {str(c_.id)}
        assert await ids("%") == {str(c_.id)}  # wildcards are literal
        assert await ids("_") == {str(c_.id)}
        assert await ids("nothing like this") == set()
        assert len(await ids("   ")) == 3  # blank query: no filter
        too_long = await c.get(PROJECTS, params={"q": "x" * 101})
        nul = await c.get(PROJECTS, params={"q": "a\x00b"})
    assert too_long.status_code == 422
    assert nul.status_code == 422
    assert _detail_fields(nul.json()) == ["query.q"]


async def test_cursor_pagination(crew: Crew) -> None:
    created = [str((await crew.create(name=f"Job {n}")).id) for n in range(5)]
    # Distinct created_at values that disagree with id order (plus one tie, broken by id), so
    # both halves of the (created_at, id) keyset comparison are exercised across page bounds.
    base = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)
    for project_id, minutes in zip(created, [3, 1, 4, 1, 5], strict=True):
        await crew.db.execute(
            update(Project)
            .where(Project.id == UUID(project_id))
            .values(created_at=base + timedelta(minutes=minutes))
        )
    await crew.db.commit()
    expected = [created[i] for i in (4, 2, 0, 3, 1)]  # newest first; tie: higher id first
    seen: list[str] = []
    async with await crew.client("owner") as c:
        cursor = None
        for _ in range(4):
            params: dict[str, Any] = {"limit": 2}
            if cursor:
                params["cursor"] = cursor
            page = (await c.get(PROJECTS, params=params)).json()
            seen += [p["id"] for p in page["items"]]
            cursor = page["next_cursor"]
            if cursor is None:
                break
        bad = await c.get(PROJECTS, params={"cursor": "not-a-cursor"})
        too_many = await c.get(PROJECTS, params={"limit": 101})
        crafted = [
            await c.get(PROJECTS, params={"cursor": encode_cursor([created_at, str(uuid4())])})
            for created_at in BAD_CURSOR_TIMESTAMPS
        ]
        not_uuid = await c.get(
            PROJECTS, params={"cursor": encode_cursor(["2027-03-01T12:00:00+00:00", "nope"])}
        )
    assert seen == expected  # newest first, nothing missed or repeated
    assert cursor is None
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "invalid_cursor"
    assert too_many.status_code == 422
    for value, response in zip(BAD_CURSOR_TIMESTAMPS, crafted, strict=True):
        assert response.status_code == 422, (value, response.text)
        assert response.json()["error"]["code"] == "invalid_cursor", value
    assert not_uuid.status_code == 422
    assert not_uuid.json()["error"]["code"] == "invalid_cursor"


# Cursor timestamps that must be a 422, never a 500: the first two parse but overflow when
# converted to UTC (review S1-008 B1); the rest aren't valid aware datetimes in range.
BAD_CURSOR_TIMESTAMPS: list[Any] = [
    "0001-01-01T00:00:00+14:00",
    "9999-12-31T23:59:59-14:00",
    "0001-01-01T00:00:00+00:01",
    "2027-03-01T12:00:00",  # no offset
    "10000-01-01T00:00:00+00:00",
    "0000-01-01T00:00:00+00:00",
    "-0001-01-01T00:00:00+00:00",
    "infinity",
    "",
    17,
    None,
]


# --- AC6 ----------------------------------------------------------------------------------------


async def test_status_change_recorded(crew: Crew) -> None:
    project = await crew.create()
    async with await crew.client("project_manager") as c:
        response = await c.post(f"{PROJECTS}/{project.id}/status", json={"status": "closed"})
        again = await c.post(f"{PROJECTS}/{project.id}/status", json={"status": "closed"})
        bad = await c.post(f"{PROJECTS}/{project.id}/status", json={"status": "done"})
        listed = await c.get(PROJECTS)
        read = await c.get(f"{PROJECTS}/{project.id}")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "closed"
    changed_at = datetime.fromisoformat(response.json()["status_changed_at"])
    assert changed_at > project.status_changed_at
    assert again.status_code == 200
    assert bad.status_code == 422
    row = await crew.db.scalar(select(Project).where(Project.id == project.id))
    assert row is not None
    assert row.status_changed_by_user_id == crew.pm.id
    audits = (
        await crew.db.scalars(
            select(AuditLog).where(
                AuditLog.entity_id == project.id, AuditLog.action == "project.status_changed"
            )
        )
    ).all()
    assert len(audits) == 1  # setting the same status again records nothing
    assert audits[0].actor_user_id == crew.pm.id
    assert audits[0].metadata_ == {"from": "pre_construction", "to": "closed"}
    # Closed: hidden from the default list, still readable by id.
    assert str(project.id) not in {p["id"] for p in listed.json()["items"]}
    assert read.status_code == 200
    assert read.json()["status"] == "closed"


# --- AC7 ----------------------------------------------------------------------------------------


async def test_archive_soft_deletes(crew: Crew) -> None:
    project = await crew.create()
    async with await crew.client("owner") as c:
        response = await c.delete(f"{PROJECTS}/{project.id}")
        read = await c.get(f"{PROJECTS}/{project.id}")
        again = await c.delete(f"{PROJECTS}/{project.id}")
        patch = await c.patch(f"{PROJECTS}/{project.id}", json={"name": "Back"})
        listed = await c.get(PROJECTS, params=[("status", s.value) for s in ProjectStatus])
    assert response.status_code == 204
    assert response.content == b""
    assert read.status_code == 404
    assert read.json()["error"]["code"] == "not_found"
    assert again.status_code == 404
    assert patch.status_code == 404
    assert listed.json()["items"] == []
    row = await crew.db.scalar(select(Project).where(Project.id == project.id))
    assert row is not None
    assert row.deleted_at is not None
    assert row.name == "Kitchen remodel"
    archived = await crew.db.scalar(
        select(AuditLog).where(
            AuditLog.entity_id == project.id, AuditLog.action == "project.archived"
        )
    )
    assert archived is not None
    assert archived.actor_user_id == crew.owner.id


async def test_unknown_and_malformed_ids(crew: Crew) -> None:
    async with await crew.client("owner") as c:
        unknown = await c.get(f"{PROJECTS}/{uuid4()}")
        malformed = await c.get(f"{PROJECTS}/not-a-uuid")
    assert unknown.status_code == 404
    assert malformed.status_code == 422


async def test_dates_round_trip_as_iso(crew: Crew) -> None:
    project = await crew.create(start_date="2027-02-01")
    assert project.start_date == date(2027, 2, 1)
