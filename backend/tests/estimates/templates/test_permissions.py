"""S2-010 AC7: Owner and Project Manager manage templates, Office reads, Field, Client and Sub get
403 on every template route."""

from typing import Any

import pytest

from tests.estimates.header.kit import Crew
from tests.estimates.lines.kit import body, make_estimate
from tests.estimates.templates.kit import (
    T_GROUPS,
    T_LINES,
    TEMPLATES,
    seeded_template,
)


class Ids:
    def __init__(self, template: Any, group: Any, line: Any, code: Any, estimate: Any, lead: Any):
        self.template, self.group, self.line, self.code = template, group, line, code
        self.estimate, self.lead = estimate, lead
        self.group_ids: list[str] = []

    def reads(self) -> list[tuple[str, str, dict[str, Any] | None]]:
        return [
            ("GET", TEMPLATES, None),
            ("GET", f"{TEMPLATES}/{self.template}", None),
            ("GET", f"{TEMPLATES}/{self.template}/sheet", None),
        ]

    def writes(self) -> list[tuple[str, str, dict[str, Any] | None]]:
        t, g, line = self.template, self.group, self.line
        return [
            (
                "POST",
                f"{TEMPLATES}/from-estimate",
                {"estimate_id": str(self.estimate), "name": "Brand new"},
            ),
            ("PATCH", f"{TEMPLATES}/{t}", {"name": "Renamed"}),
            ("POST", f"{TEMPLATES}/{t}/start", {"lead_id": str(self.lead)}),
            ("POST", f"{TEMPLATES}/{t}/groups/reorder", {"group_ids": self.group_ids}),
            ("POST", f"{TEMPLATES}/{t}/groups", {"name": "New"}),
            ("POST", f"{TEMPLATES}/{t}/lines", body(self.code)),
            ("PATCH", f"{T_GROUPS}/{g}", {"name": "Renamed"}),
            ("PATCH", f"{T_LINES}/{line}", {"quantity": "2"}),
            ("POST", f"{T_LINES}/{line}/duplicate", {}),
            ("POST", f"{T_LINES}/{line}/move", {"group_id": str(g), "position": 0}),
            ("DELETE", f"{T_LINES}/{line}", None),
            ("DELETE", f"{T_GROUPS}/{g}", None),
            ("DELETE", f"{TEMPLATES}/{t}", None),
        ]


@pytest.fixture
async def ids(crew: Crew) -> Ids:
    template, code = await seeded_template(crew, "Perms")
    estimate = await make_estimate(crew.db, await crew.ctx("owner"))
    lead = await crew.lead()
    async with await crew.client("owner") as c:
        sheet = (await c.get(f"{TEMPLATES}/{template['id']}/sheet")).json()
    ids = Ids(
        template["id"], sheet["groups"][0]["id"], sheet["lines"][0]["id"], code, estimate, lead
    )
    ids.group_ids = [g["id"] for g in reversed(sheet["groups"])]
    return ids


@pytest.mark.parametrize("role", ["owner", "project_manager"])
async def test_owner_and_pm_can_do_everything(crew: Crew, ids: Ids, role: str) -> None:
    async with await crew.client(role) as c:
        for method, url, payload in ids.reads():
            r = await c.request(method, url, json=payload)
            assert r.status_code == 200, (method, url, r.text)
        listed = (await c.get(TEMPLATES)).json()["items"]
        assert listed[0]["editable"] is True
        for method, url, payload in ids.writes():
            r = await c.request(method, url, json=payload)
            assert r.status_code in (200, 201, 204), (method, url, r.status_code, r.text)


async def test_office_reads_but_cannot_write(crew: Crew, ids: Ids) -> None:
    async with await crew.client("office") as c:
        for method, url, payload in ids.reads():
            r = await c.request(method, url, json=payload)
            assert r.status_code == 200, (method, url, r.text)
        sheet = (await c.get(f"{TEMPLATES}/{ids.template}/sheet")).json()
        assert sheet["template"]["editable"] is False
        assert len(sheet["lines"]) == 4  # can open it read-only
        for method, url, payload in ids.writes():
            r = await c.request(method, url, json=payload)
            assert r.status_code == 403, (method, url, r.status_code)
    async with await crew.client("owner") as c:
        sheet = (await c.get(f"{TEMPLATES}/{ids.template}/sheet")).json()
        assert sheet["template"]["name"] == "Perms"  # nothing changed
        assert len(sheet["lines"]) == 4


@pytest.mark.parametrize("role", ["field", "client", "sub"])
async def test_field_client_sub_get_403_everywhere(crew: Crew, ids: Ids, role: str) -> None:
    async with await crew.client(role) as c:
        for method, url, payload in [*ids.reads(), *ids.writes()]:
            r = await c.request(method, url, json=payload)
            assert r.status_code == 403, (method, url, r.status_code)
            assert "Perms" not in r.text
            assert "price" not in r.text
    async with await crew.client("owner") as c:
        assert len((await c.get(f"{TEMPLATES}/{ids.template}/sheet")).json()["lines"]) == 4


async def test_unauthenticated_is_401(crew: Crew, ids: Ids) -> None:
    from tests.helpers.client import ApiClient

    async with ApiClient(crew.app) as c:
        for method, url, payload in [*ids.reads(), *ids.writes()]:
            r = await c.request(method, url, json=payload)
            assert r.status_code in (401, 403), (method, url, r.status_code)
