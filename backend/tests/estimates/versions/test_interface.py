"""S2-009 AC7: the service interface Sprint 3 calls (user and system variants, tolerant cases)."""

from uuid import uuid4

import pytest
from sqlalchemy import update

from app.core.errors import ConflictError, NotFoundError
from app.modules.estimates.header.models import Estimate
from app.modules.estimates.versions import service as versions
from app.modules.estimates.versions.service import TransitionOutcome as Out
from tests.estimates.header.kit import Crew
from tests.estimates.versions.kit import (
    BASE,
    accepted_estimate,
    audit_rows,
    draft_with_lines,
    get,
    sent_estimate,
    status_rows,
)


async def _row(crew: Crew, estimate_id: object) -> Estimate:
    row = await crew.db.get(Estimate, estimate_id, populate_existing=True)
    assert row is not None
    return row


async def test_proposal_path_sent_then_accepted_with_ctx(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await draft_with_lines(crew.db, ctx)
    sent = await versions.mark_sent(crew.db, ctx, estimate_id)
    assert sent.status.value == "sent"
    accepted = await versions.mark_accepted(crew.db, ctx, estimate_id)
    assert accepted.status.value == "accepted"
    assert accepted.accepted_at is not None
    history = await versions.list_status_history(crew.db, ctx, estimate_id)
    assert [(h.from_status, h.to_status) for h in history] == [
        (history[0].from_status, "accepted"),
        (history[1].from_status, "sent"),
    ]


async def test_proposal_path_sent_then_accepted_with_system_actor(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await draft_with_lines(crew.db, ctx)
    first = await versions.system_mark_sent(
        crew.db, organization_id=crew.org_id, estimate_id=estimate_id
    )
    assert (first.outcome, first.status.value) == (Out.DONE, "sent")
    second = await versions.system_mark_accepted(
        crew.db,
        organization_id=crew.org_id,
        estimate_id=estimate_id,
        actor_user_id=crew.users["owner"].id,
    )
    assert (second.outcome, second.status.value) == (Out.DONE, "accepted")
    rows = await status_rows(crew.db, estimate_id)
    assert [(r.to_status, r.actor_kind) for r in rows] == [
        ("sent", "system"),
        ("accepted", "system"),
    ]
    assert rows[0].changed_by_user_id is None
    assert rows[1].changed_by_user_id == crew.users["owner"].id
    audits = await audit_rows(crew.db, estimate_id, "estimate.status_changed")
    assert {a.metadata_["actor_kind"] for a in audits} == {"system"}
    assert (await get(crew.db, ctx, estimate_id)).status.value == "accepted"


async def test_invalid_jump_rejected(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await draft_with_lines(crew.db, ctx)
    with pytest.raises(ConflictError) as err:
        await versions.mark_accepted(crew.db, ctx, estimate_id)
    assert err.value.code == "invalid_transition"
    with pytest.raises(ConflictError):
        await versions.system_mark_accepted(
            crew.db, organization_id=crew.org_id, estimate_id=estimate_id
        )
    assert (await _row(crew, estimate_id)).status == "draft"
    assert await status_rows(crew.db, estimate_id) == []


async def test_system_wrong_org_404(crew: Crew, other_crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await sent_estimate(crew.db, ctx)
    for call in (
        versions.system_mark_sent,
        versions.system_mark_accepted,
        versions.system_reopen_as_draft,
    ):
        with pytest.raises(NotFoundError):
            await call(crew.db, organization_id=other_crew.org_id, estimate_id=estimate_id)
        with pytest.raises(NotFoundError):
            await call(crew.db, organization_id=crew.org_id, estimate_id=uuid4())
    await crew.db.rollback()
    row = await _row(crew, estimate_id)
    assert row.status == "sent"
    assert len(await status_rows(crew.db, estimate_id)) == 1


async def test_mark_sent_twice_is_noop(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await draft_with_lines(crew.db, ctx)
    await versions.mark_sent(crew.db, ctx, estimate_id)
    row = await _row(crew, estimate_id)
    lock_version, changed_at = row.lock_version, row.status_changed_at
    again = await versions.mark_sent(crew.db, ctx, estimate_id)
    system = await versions.system_mark_sent(
        crew.db, organization_id=crew.org_id, estimate_id=estimate_id
    )
    assert again.status.value == "sent"
    assert system.outcome is Out.ALREADY_IN_STATE
    row = await _row(crew, estimate_id)
    assert (row.lock_version, row.status_changed_at) == (lock_version, changed_at)
    assert len(await status_rows(crew.db, estimate_id)) == 1
    assert len(await audit_rows(crew.db, estimate_id, "estimate.status_changed")) == 1


async def test_reopen_outcomes(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await sent_estimate(crew.db, ctx)
    reopened = await versions.reopen_as_draft(crew.db, ctx, estimate_id)
    assert (reopened.outcome, reopened.status.value) == (Out.REOPENED, "draft")
    again = await versions.reopen_as_draft(crew.db, ctx, estimate_id)
    assert again.outcome is Out.ALREADY_DRAFT
    assert len(await status_rows(crew.db, estimate_id)) == 3 - 1  # sent, then draft

    accepted = await accepted_estimate(crew.db, ctx)
    before = await status_rows(crew.db, accepted)
    not_sent = await versions.reopen_as_draft(crew.db, ctx, accepted)
    assert (not_sent.outcome, not_sent.status.value) == (Out.NOT_SENT, "accepted")
    assert len(await status_rows(crew.db, accepted)) == len(before)

    # a Sent row that is no longer the latest (can't happen through the service): defensive
    stale = await sent_estimate(crew.db, ctx)
    await crew.db.execute(update(Estimate).where(Estimate.id == stale).values(is_latest=False))
    await crew.db.commit()
    newer = await versions.reopen_as_draft(crew.db, ctx, stale)
    assert newer.outcome is Out.NEWER_VERSION_EXISTS
    assert (await _row(crew, stale)).status == "sent"

    async with await crew.client("owner") as c:
        for status_id in (accepted, stale):
            r = await c.post(f"{BASE}/{status_id}/reopen", json={})
            assert r.status_code == 409
            assert r.json()["error"]["code"] == "invalid_transition"
        draft = await draft_with_lines(crew.db, ctx)
        assert (await c.post(f"{BASE}/{draft}/reopen", json={})).status_code == 200


async def test_system_reopen_tolerant_commit_false(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    estimate_id = await sent_estimate(crew.db, ctx)
    accepted = await accepted_estimate(crew.db, ctx)
    result = await versions.system_reopen_as_draft(
        crew.db, organization_id=crew.org_id, estimate_id=estimate_id
    )
    assert result.outcome is Out.REOPENED
    assert (await _row(crew, estimate_id)).status == "draft"  # visible in this transaction
    await crew.db.rollback()  # the caller owns the transaction: nothing was committed
    assert (await _row(crew, estimate_id)).status == "sent"
    refused = await versions.system_reopen_as_draft(
        crew.db, organization_id=crew.org_id, estimate_id=accepted
    )
    assert refused.outcome is Out.NOT_SENT
    committed = await versions.system_reopen_as_draft(
        crew.db, organization_id=crew.org_id, estimate_id=estimate_id, commit=True
    )
    assert committed.outcome is Out.REOPENED
    assert (await _row(crew, estimate_id)).status == "draft"


async def test_system_accept_superseded_returns_outcome(crew: Crew) -> None:
    ctx = await crew.ctx("owner")
    v1 = await sent_estimate(crew.db, ctx)
    await versions.create_new_version(crew.db, ctx, v1)
    result = await versions.system_mark_accepted(
        crew.db, organization_id=crew.org_id, estimate_id=v1
    )
    assert (result.outcome, result.status.value) == (Out.SUPERSEDED, "superseded")
    assert (await _row(crew, v1)).status == "superseded"
    done = await accepted_estimate(crew.db, ctx)
    again = await versions.system_mark_accepted(
        crew.db, organization_id=crew.org_id, estimate_id=done
    )
    assert again.outcome is Out.ALREADY_ACCEPTED
    assert len(await status_rows(crew.db, done)) == 2
    with pytest.raises(ConflictError):  # the user variant refuses both
        await versions.mark_accepted(crew.db, ctx, v1)
