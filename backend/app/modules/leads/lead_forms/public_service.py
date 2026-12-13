"""Public lead form services (S1-006): no user, no TenantContext.

The organization comes only from the form's public key (`core.system_resolve_public_form`); the
request body can't select one. Unknown, malformed and disabled keys all give the same neutral 404.
Abuse controls: a per-IP submit limit counted before the form lookup (so key guessing is
throttled too), a per-form cap, a per-IP view limit, a honeypot field (a tripped trap is saved as
a lead flagged possible spam, so no real visitor is lost to browser autofill) and an idempotency
ledger.
Rate limits fail open when Redis is down (S0-006 rule, confirmed by the human). The request body
is never logged (PII); logs carry the organization and form ids only.
"""

from uuid import UUID

import structlog
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, ErrorDetail, NotFoundError, RateLimitedError
from app.core.ratelimit import RateLimiter
from app.modules.contacts import service as contacts
from app.modules.leads import service as leads
from app.modules.leads.lead_forms import core
from app.modules.leads.lead_forms.models import LeadForm, LeadFormSubmission
from app.modules.leads.lead_forms.public_schemas import (
    LeadFormSubmission as SubmissionIn,
)
from app.modules.leads.lead_forms.public_schemas import (
    LeadFormSubmitResult,
    PublicLeadFormOut,
)

_log = structlog.get_logger("app.lead_forms")

FORM_UNAVAILABLE = "This form isn't available."
TRY_LATER = "Please try again later."

SUBMIT_IP_LIMIT = 5
SUBMIT_IP_WINDOW_S = 600
SUBMIT_FORM_LIMIT = 100
SUBMIT_FORM_WINDOW_S = 3600
SPAM_FORM_LIMIT = 20  # flagged submissions saved per form and hour; over it: 429, nothing saved
VIEW_IP_LIMIT = 120
VIEW_IP_WINDOW_S = 600

_UNKNOWN_IP = "unknown"
# contacts' field names -> this form's request fields
_CONTACT_FIELDS = {"name": "body.name", "email": "body.email", "phone": "body.phone"}


async def _limit(
    rl: RateLimiter,
    name: str,
    identifier: str,
    limit: int,
    window_s: int,
    *,
    event: str = "lead_form_rate_limited",
) -> None:
    if await rl.hit(name, identifier, window_s) > limit:
        _log.info(event, limit=name)
        raise RateLimitedError(TRY_LATER, retry_after=await rl.ttl(name, identifier, window_s))


async def _resolve(db: AsyncSession, public_key: str) -> LeadForm:
    form = await core.system_resolve_public_form(db, public_key)
    if form is None:
        raise NotFoundError(FORM_UNAVAILABLE)
    return form


def _thanks(form: LeadForm) -> LeadFormSubmitResult:
    return LeadFormSubmitResult(message=f"Thanks, {form.company_name} will be in touch.")


def compose_notes(data: SubmissionIn, *, possible_spam: bool = False) -> str:
    """The lead's notes: what the visitor typed, kept even when an existing contact is reused.
    At most about 2,850 characters, well within the 5,000 of `leads.notes`."""
    lines = [
        "Submitted through the website form.",
        f"Name: {data.name}",
        f"Email: {data.email}",
    ]
    if possible_spam:
        lines.insert(1, "Possible spam: a hidden field on the form was filled in.")
    if data.phone:
        lines.append(f"Phone: {data.phone}")
    if data.address:
        lines.append(f"Project address: {data.address}")
    if data.message:
        lines += ["", data.message]
    return "\n".join(lines)


def _remap(exc: BusinessRuleError) -> BusinessRuleError:
    details = [
        ErrorDetail(
            field=_CONTACT_FIELDS.get(d.field or "", "body"),
            message=d.message,
            code=d.code,
        )
        for d in exc.details or []
    ]
    return BusinessRuleError(exc.message, details=details or None)


async def get_public_form(
    db: AsyncSession, rl: RateLimiter, *, public_key: str, ip: str | None
) -> PublicLeadFormOut:
    await _limit(rl, "lead_form_view_ip", ip or _UNKNOWN_IP, VIEW_IP_LIMIT, VIEW_IP_WINDOW_S)
    form = await _resolve(db, public_key)
    return PublicLeadFormOut(company_name=form.company_name)


async def submit_public_form(
    db: AsyncSession,
    rl: RateLimiter,
    *,
    public_key: str,
    data: SubmissionIn,
    ip: str | None,
) -> LeadFormSubmitResult:
    """Create one contact (or reuse the oldest active one with this email) and one New lead in
    the form's organization, in one transaction. A repeated `submission_id` returns the same success
    result and writes nothing. A filled honeypot also returns that result, but saves a lead flagged
    as possible spam (no contact record; only Owners and PMs can list it), up to a per-form cap,
    then the standard 429."""
    # 1. per-IP limit, before the lookup, so guessing keys is throttled too
    await _limit(rl, "lead_form_submit_ip", ip or _UNKNOWN_IP, SUBMIT_IP_LIMIT, SUBMIT_IP_WINDOW_S)
    # 2. resolve: the only source of the organization
    form = await _resolve(db, public_key)
    # 3. honeypot: the visitor still sees a success; the submission is saved as possible spam (a
    # real person whose browser filled the hidden field is not lost), under its own per-form cap
    # (counted below, after the duplicate check) so a bot can't use up the budget real visitors
    # share. Over that cap the visitor gets the standard 429, never a silent success.
    possible_spam = bool(data.hp_k3x9)
    if possible_spam:
        _log.info("lead_form_honeypot", lead_form_id=str(form.id))
    else:
        # 4. per-form cap: one organization's pipeline can't be flooded from many addresses
        await _limit(
            rl, "lead_form_submit_form", str(form.id), SUBMIT_FORM_LIMIT, SUBMIT_FORM_WINDOW_S
        )
    organization_id: UUID = form.organization_id
    result = _thanks(form)
    lead_form_id = form.id
    try:
        # 5. one transaction: the ledger row first (a concurrent duplicate waits on the unique
        # index, then inserts nothing), then the contact and the lead
        ledger_id = await db.scalar(
            insert(LeadFormSubmission)
            .values(
                organization_id=organization_id,
                lead_form_id=lead_form_id,
                submission_id=data.submission_id,
            )
            .on_conflict_do_nothing(
                index_elements=[
                    LeadFormSubmission.organization_id,
                    LeadFormSubmission.submission_id,
                ]
            )
            .returning(LeadFormSubmission.id)
        )
        if ledger_id is None:
            await db.commit()  # nothing was written; ends the transaction
            _log.info("lead_form_duplicate", lead_form_id=str(lead_form_id))
            return result
        if possible_spam:
            # Over the cap: 429 and the ledger row rolls back, so a retry later is not a duplicate.
            await _limit(
                rl,
                "lead_form_spam_form",
                str(lead_form_id),
                SPAM_FORM_LIMIT,
                SUBMIT_FORM_WINDOW_S,
                event="lead_form_spam_dropped_over_cap",
            )
        contact_id: UUID | None = None  # no contact record is created for possible spam
        if not possible_spam:
            try:
                contact, _created = await contacts.system_get_or_create_by_email(
                    db,
                    organization_id=organization_id,
                    email=data.email,
                    name=data.name,
                    phone=data.phone,
                    commit=False,
                )
            except BusinessRuleError as exc:
                raise _remap(exc) from None
            contact_id = contact.id
        lead_id = await leads.system_create_inbound_lead(
            db,
            organization_id=organization_id,
            contact_id=contact_id,
            title=data.name,
            address=data.address,
            project_type=data.project_type,
            notes=compose_notes(data, possible_spam=possible_spam),
            possible_spam=possible_spam,
            commit=False,
        )
        ledger = await db.get(LeadFormSubmission, ledger_id)
        if ledger is None:  # pragma: no cover - inserted above in this transaction
            raise NotFoundError(FORM_UNAVAILABLE)
        ledger.lead_id = lead_id
        await db.commit()
    except NotFoundError:
        # The organization was deleted or the contact vanished mid-request: same neutral answer.
        await db.rollback()
        raise NotFoundError(FORM_UNAVAILABLE) from None
    except Exception:
        await db.rollback()
        raise
    _log.info(
        "lead_form_submitted", organization_id=str(organization_id), lead_form_id=str(lead_form_id)
    )
    return result
