# S1-002: Contacts (clients, subs, vendors)

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S1 / Phase 1 MVP build ("Sell") |
| MVP module | M2 Leads / CRM (contacts); feeds M3, M14 |
| Size | M |
| Dependencies | S1-001 |
| Branch | `ticket/S1-002-contacts` |

---

## User story
As a **project manager or office user**, I want **one place to keep the people I deal with (homeowners, subcontractors, vendors) and to find them fast**, so that **I enter each person once and reuse them on leads and projects**.

## Context
MVP spec §6 `Contact(type[client|sub|vendor], company, name, email, phone, trade)` and M2 ("contact(s)" on a lead). Contacts are the shared directory used by leads (S1-003), the public lead form (S1-006), project clients (S1-009) and, later, sub access (M14). Internal data: contacts are never visible to clients or subs. Mission principle 3: keep it simple, so there are no custom fields and no import in this sprint (CSV import is Phase 4).

## Acceptance criteria
- [ ] AC1: Given a user with `contacts.manage`, when they create a contact with type (client, sub or vendor) and a name or a company, then it is saved and appears in the contact list. Optional fields: email, phone, trade (shown only for sub and vendor), address, notes.
- [ ] AC2: Validation: a contact needs at least a name or a company (inline error otherwise); the email, when given, must be a valid address; type must be one of the three values; text fields have length limits (name and company 120, notes 2000) with inline errors on the form and the standard error envelope from the API.
- [ ] AC3: Given many contacts, when the user types in the search box, then the list filters by name, company, email or phone (case-insensitive, partial match), and a type filter narrows it to client, sub or vendor. The list is paginated and sorted by name.
- [ ] AC4: Given a contact, when the user edits it, then changes are saved; when they archive it, then it disappears from the list and from pickers but is not hard-deleted, and existing leads or projects that reference it still show its name.
- [ ] AC5: Duplicate warning: given an existing contact with the same email in the same organization, when a user creates another with that email, then the API returns a clear "possible duplicate" response that names the existing contact, and the form lets the user open the existing one or save anyway. Saving anyway succeeds.
- [ ] AC6: Permissions: Owner, Project Manager and Office (`contacts.manage`) can create, read, edit and archive. Field, Client and Sub get 403 on every contacts endpoint, and Contacts is hidden from the Field navigation.
- [ ] AC7: Tenancy: another organization cannot list, read, update or archive these contacts (404); the same email may exist as a contact in two organizations. The new table is registered in the tenant-isolation registry with get, list, update and delete isolation tests.
- [ ] AC8: Other S1 tickets can use contacts through a service interface (find by id, search, create, get-or-create by email), not through the contacts tables, as required by the layering rule.
- [ ] AC9: Mobile: list, search and the create form are usable at 375 px (single column, 44 px targets, tap-to-call and tap-to-email on phone and email values).
- [ ] AC10: Empty state: with no contacts, the list shows a message and an "Add your first contact" button. Search with no match shows "No contacts match".
- [ ] AC11 *(proposed by cto-architect at the orchestrator's request for S1-009; product-manager to confirm)*: Other modules can read contact summaries (name, company, type, email, phone, archived) for contact IDs they already hold, as any builder role with app access, including Field, without `contacts.manage`. This read is a service interface only (no new endpoint), returns only contacts of the caller's organization, and doesn't change AC6 (the contacts endpoints and screens stay closed to Field).

## Out of scope
- CSV import (Phase 4), custom fields, merge duplicates, contact photos.
- Sub insurance expiration and the sub directory features of M14.
- Linking contacts to leads or projects (those tickets do it).
- Email or SMS sending.

## Dependencies
- **Depends on:** S1-001 (module wiring, navigation).
- **Blocks:** S1-003 (lead contacts), S1-006 (public form creates contacts), S1-009 (project clients).
- **Can be built in parallel with:** S1-008 (projects core), S1-011 (files upload; after S1-008's interface is agreed), S1-012, S1-013. It touches only the contacts module and the Contacts screens.

---

## Technical approach
*(cto-architect)*

File ownership for the whole contacts and leads track: `docs/architecture/sprint1-leads-contacts-layout.md`. This ticket writes only inside `backend/app/modules/contacts/` (package and empty `router.py` created by S1-001), its migration, its registry section file `backend/tests/tenancy/sections/contacts.py`, `backend/tests/contacts/`, `frontend/src/features/contacts/` (replacing the S1-001 `ContactsPage.tsx` placeholder) and two new route files. It uses the S1-001 helpers `core/pagination`, `RequirePermission`, `EmptyState`, `LoadMoreButton` and `lib/pagination.ts`.

**Data / migrations:** one add-only migration, `…_contacts`.

| Column | Type / rule |
|---|---|
| `id` | UUID PK (`uuid7`) |
| `organization_id` | UUID NOT NULL FK `organizations.id` |
| `type` | `varchar(10) NOT NULL`, `CHECK (type IN ('client','sub','vendor'))` |
| `name`, `company` | `varchar(120) NULL` each; `CHECK (coalesce(btrim(name),'') <> '' OR coalesce(btrim(company),'') <> '')` named `ck_contacts_name_or_company` |
| `email` | `varchar(320) NULL`, stored `strip().lower()` |
| `phone` | `varchar(40) NULL` |
| `trade` | `varchar(80) NULL`; the service forces NULL when `type = 'client'` |
| `address` | `varchar(300) NULL` |
| `notes` | `varchar(2000) NULL` |
| `created_by_user_id`, `updated_by_user_id` | UUID NULL FK `users.id` (NULL when created by the public form) |
| `created_at`, `updated_at` | `Timestamps` mixin |
| `deleted_at` | `timestamptz NULL` (archive = soft delete; tech-stack §5 naming; the UI says "Archive") |
| `sort_name` | generated `lower(coalesce(nullif(btrim(name),''), company))` STORED |
| `search_text` | generated STORED: `lower(coalesce(name,'') \|\| ' ' \|\| coalesce(company,'') \|\| ' ' \|\| coalesce(email,'') \|\| ' ' \|\| coalesce(phone,'') \|\| ' ' \|\| regexp_replace(coalesce(phone,''), '\D', '', 'g'))` (only immutable functions; no `concat_ws`) |

Indexes: `ix_contacts_org_sort (organization_id, sort_name, id) WHERE deleted_at IS NULL`; `ix_contacts_org_email (organization_id, email)`; `ix_contacts_search_trgm` GIN `(search_text gin_trgm_ops)` (`pg_trgm` exists since S0-004). No unique constraint on email (AC5 "save anyway"; AC7 same email in two orgs).

**Backend (module, services, endpoints, permissions, jobs):** module `app/modules/contacts/` (`models.py`, `schemas.py`, `service.py`, `router.py`). No jobs (`jobs.py` stays empty).

*Schemas*
- `ContactType = Literal["client","sub","vendor"]`.
- Text fields use `Annotated[str, StringConstraints(strip_whitespace=True, max_length=N)]`; empty strings become `None`. `email: EmailStr | None` (normalized lower). `phone` max 40, pattern `^[0-9+().\-\s xX#]*$`.
- `ContactCreate{type, name?, company?, email?, phone?, trade?, address?, notes?, confirm_duplicate: bool = False}`. A `model_validator` raises `PydanticCustomError("name_or_company_required", "Enter a name or a company.")` with loc `name` when both are blank.
- `ContactUpdate`: same fields, all optional (PATCH semantics via `model_fields_set`); the name-or-company rule is checked on the **merged** result in the service (422 `BusinessRuleError` with field `body.name`).
- `ContactOut{id, type, name, company, display_name, email, phone, trade, address, notes, archived: bool, created_at, updated_at}`. `display_name` = name, else company.
- `ContactSummary{id, type, name, company, display_name, email, phone, archived}` (for other modules and pickers; no notes, address or trade).
- `class ContactPage(CursorPage[ContactOut])` (S1-001 `core/pagination`).
- `ContactDuplicateConflict{error: ErrorBody, duplicates: list[ContactSummary]}`: a superset of the S0-004 `ErrorResponse` (same `error` key), used only for the 409 below.

*Service (`service.py`)*. Endpoint-facing functions call `ctx.require(Perm.CONTACTS_MANAGE)`. Interface functions for other modules (AC8, AC11) require only `Perm.APP_ACCESS` (so Field users on S1-009 project screens can read client name and phone); the calling module enforces its own permission (documented in each docstring). Client and Sub contexts have no `app.access`, so they can never call them.
```python
# endpoint-facing
async def list_contacts(db, ctx, *, q: str | None, type: ContactType | None, cursor: str | None, limit: int = 50) -> ContactPage
async def get_contact(db, ctx, contact_id: UUID) -> ContactOut                         # archived contacts are still readable
async def create_contact(db, ctx, data: ContactCreate, *, commit: bool = True) -> ContactOut  # raises PossibleDuplicateError
async def update_contact(db, ctx, contact_id: UUID, data: ContactUpdate) -> ContactOut   # archived -> NotFoundError
async def archive_contact(db, ctx, contact_id: UUID) -> None                              # sets deleted_at; archived -> NotFoundError
# interface for other modules (AC8, AC11); all require only app.access
async def get_contact_summaries(db, ctx, ids: Collection[UUID]) -> dict[UUID, ContactSummary]   # includes archived; foreign ids simply absent; max 500 ids
async def search_contact_ids(db, ctx, q: str, *, limit: int = 500) -> list[UUID]               # includes archived (lead search)
async def assert_contacts_linkable(db, ctx, ids: Collection[UUID]) -> None   # NotFoundError if any id is not in ctx's org; BusinessRuleError("contact_archived") if archived
async def create_linked_contact(db, ctx, *, type: ContactType, name: str, email: str | None, phone: str | None, commit: bool = True) -> ContactSummary  # no duplicate check
async def get_or_create_by_email(db, ctx, *, email: str, name: str, phone: str | None, type: ContactType = "client", commit: bool = True) -> tuple[ContactSummary, bool]
async def system_get_or_create_by_email(db, *, organization_id: UUID, email: str, name: str, phone: str | None, commit: bool = True) -> tuple[ContactSummary, bool]
```
- **Get-or-create rule:** match the **oldest non-archived** contact in the org whose normalized email equals the input; if none, create a `client` contact. An existing contact is **never modified** (form input is untrusted). `system_…` is the documented no-user variant for S1-006; `created_by_user_id` stays NULL.
- **Duplicate rule (AC5):** in `create_contact`, when `email` is set and `confirm_duplicate` is false, look up non-archived contacts in the org with that email (max 5, oldest first). If any, raise `PossibleDuplicateError(duplicates: list[ContactSummary])` (module-local subclass of `ConflictError`). With `confirm_duplicate=True` it saves.
- **Search (AC3):** `q` is trimmed, 1..100 chars, lower-cased, `LIKE`-escaped (`%`, `_`, `\`), matched as `search_text LIKE '%' || :q || '%'`; if `q` contains digits, also match its digits-only form. Filter `deleted_at IS NULL`, optional `type`. Order `sort_name, id`.
- **Cursor pagination:** keyset on `(sort_name, id)` with S1-001's `encode_cursor([sort_name, id])` / `decode_cursor(cursor, arity=2)` (bad cursor gives 422 `invalid_cursor`); router params `CursorParam` and `LimitParam` (1..100, default 50); fetch `limit+1` to set `next_cursor`.
- Every query filters `organization_id = ctx.organization_id`; get/update/archive load with `WHERE id=:id AND organization_id=:org`, so foreign ids give `NotFoundError` (AC7).
- No `audit_log` writes: contacts are not financial, signature or permission data (CLAUDE.md rule 8). `created_by`/`updated_by` record authorship.

*Endpoints* (`router = APIRouter(prefix="/contacts", tags=["contacts"])`; every route uses `require_permission(Perm.CONTACTS_MANAGE)`; unsafe methods are CSRF-checked by the v1 router):

| Method and path | Request | Response |
|---|---|---|
| `GET /api/v1/contacts` | query `q?`, `type?`, `cursor?`, `limit?` | 200 `ContactPage` |
| `POST /api/v1/contacts` | `ContactCreate` | 201 `ContactOut`; **409 `ContactDuplicateConflict`** (`error.code = "possible_duplicate"`, message "A contact with this email already exists."); 422 |
| `GET /api/v1/contacts/{contact_id}` | — | 200 `ContactOut`; 404 |
| `PATCH /api/v1/contacts/{contact_id}` | `ContactUpdate` | 200 `ContactOut`; 404; 422 |
| `DELETE /api/v1/contacts/{contact_id}` | — | 204 (archive, soft); 404 |

- The 409 is produced in the router: it catches `PossibleDuplicateError` and returns `JSONResponse(409, ContactDuplicateConflict(error=ErrorBody(code="possible_duplicate", message=…, details=None, request_id=request.state.request_id), duplicates=…).model_dump(mode="json"))`, declared in `responses={409: {"model": ContactDuplicateConflict}}` so it is in the generated client.
- Operation function names (they become `contacts_<name>` operation IDs): `list_contacts`, `create_contact`, `get_contact`, `update_contact`, `archive_contact`.

**Frontend (routes, screens, components, API calls):**
- Routes: `/contacts` keeps the S1-001 route file `routes/_builder/contacts/index.tsx`; this ticket replaces the feature component `features/contacts/ContactsPage.tsx` (the list). New thin route files `routes/_builder/contacts/new.tsx` and `routes/_builder/contacts/$contactId.tsx` (detail with an Edit mode using the same form), each wrapped in `RequirePermission anyOf={[PERM.contactsManage]}`. `q` and `type` live in the URL, read with `useSearch({ strict: false })` and parsed by a Zod schema inside `ContactsPage.tsx` (invalid values ignored), written with `navigate({ search })`, so the S1-001 route file stays untouched.
- `src/features/contacts/`:
  - `queries.ts`: `contactsInfiniteQuery({q,type})` (`useInfiniteQuery` with S1-001's `cursorPageParams`, key `["org", orgId, "contacts", "list", {q, type}]`, items via `flattenPages`), `contactQuery(id)` (`["org", orgId, "contacts", id]`); mutations `useCreateContact`, `useUpdateContact`, `useArchiveContact` (invalidate `["org", orgId, "contacts"]`). Calls: `GET/POST /api/v1/contacts`, `GET/PATCH/DELETE /api/v1/contacts/{contact_id}`.
  - `schemas.ts`: Zod mirror of AC2 (name/company 120, notes 2000, email, phone pattern, name-or-company refine).
  - `ContactForm.tsx` (RHF + Zod; type as a 3-option segmented control; Trade shown only for sub/vendor; server `details` mapped with the S0-006 `applyServerErrors`).
  - `DuplicateContactDialog.tsx`: on a 409 with `code === "possible_duplicate"`, narrow `ApiError.body` to `ContactDuplicateConflict`, list the duplicates with "Open" links and a "Save anyway" button that resubmits with `confirm_duplicate: true`.
  - `ContactList.tsx`: shadcn `table` at `md+`, cards below `md`; search input debounced 250 ms bound to `q`; type filter as a native `<select>`; S1-001 `LoadMoreButton`. Phone renders as `<a href="tel:…">`, email as `<a href="mailto:…">`, each a 44 px target.
  - `ArchiveContactButton.tsx` (shadcn `alert-dialog`).
  - Empty states (AC10) with S1-001 `EmptyState`: no contacts gives "No contacts yet" plus "Add your first contact"; no match gives "No contacts match".
  - **`ContactPicker.tsx`** (exported for S1-003, S1-009). No combobox library (S1-001 rule): a labelled search `input` (debounced 250 ms, `GET /api/v1/contacts?q=…&limit=10`) with a results list below it (`role="listbox"`, each result a 44 px `role="option"` button showing `display_name`, type and email; arrow keys move, Enter picks) and a final "Create '<typed text>'" option that returns `{ kind: "new", name }` to the caller instead of calling the API. Selected value shows as a chip with a "Change" button. Note: Field users can't use the picker (it calls the `contacts.manage` list endpoint); S1-009 must only show it to roles that have `contacts.manage`.
- shadcn components: all needed ones come from S1-001 (`table`, `dialog`, `alert-dialog`, `textarea`, `badge`, `label`).
- Mobile: single column, `h-11` controls, sticky "Add contact" button on the list at 375 px, no horizontal scroll.

**Security and tenancy:**
- `organization_id` only from `TenantContext`; all reads and writes filter on it; foreign ids return 404.
- Permission enforced in the route dependency (403) and in services (`ctx.require`). Field, Client and Sub lack `contacts.manage`.
- Contacts are internal: no portal route reads them, and no field is exposed to clients or subs.
- The 409 lists only contacts from the caller's own organization.
- `system_get_or_create_by_email` trusts only a server-resolved `organization_id` (S1-006) and never updates an existing contact.

**Tests to write (mapped to ACs):** backend under `backend/tests/contacts/`.

| AC | Tests |
|---|---|
| AC1 | `test_contacts_api.py::test_create_and_list` (each type; optional fields saved; trade dropped for client); FE `ContactForm.test.tsx` (trade field visible only for sub/vendor; submit calls POST) |
| AC2 | `::test_validation` (parametrized: both name and company blank, bad email, type `"x"`, name 121, company 121, notes 2001: 422 with the right `details[].field`); DB `test_check_constraint_name_or_company`; FE Zod tests and inline error rendering |
| AC3 | `test_contacts_search.py`: name, company, email and phone partial matches, case-insensitive; digits-only phone search; `%`/`_` treated literally; type filter; sort by name; cursor pages cover all rows with no duplicates; bad cursor 422 |
| AC4 | `::test_update`; `::test_archive_hides_from_list_keeps_row` (row present with `deleted_at`; `GET /{id}` still 200 with `archived: true`; `get_contact_summaries` still returns it; `PATCH` on archived gives 404) |
| AC5 | `test_duplicates.py`: same email (different case) gives 409 `possible_duplicate` with `duplicates[0].id`; `confirm_duplicate: true` gives 201; archived contact doesn't trigger it; FE `DuplicateContactDialog.test.tsx` (Open link, Save anyway resubmits) |
| AC6 | `test_contacts_permissions.py`: Owner, PM, Office 200; Field, Client, Sub 403 on all five routes; service call with a Field ctx raises `PermissionDeniedError`; FE nav (S1-001 test covers hiding; add one route-guard test for `/contacts` as Field) |
| AC7 | section file `tests/tenancy/sections/contacts.py`: `RESOURCES = [TenantResource("contact", table="contacts", create=…, service=ServiceOps(list, get, update, delete=archive), api=ApiOps(list="GET /api/v1/contacts", get="GET /api/v1/contacts/{id}", update=("PATCH /api/v1/contacts/{id}", lambda: {"notes": "x"}), delete="DELETE /api/v1/contacts/{id}"))]`; `SCOPED_ROUTES = [ScopedRoute("POST /api/v1/contacts", proof="tests/contacts/test_contacts_api.py::test_create_never_sees_other_org_duplicates")]` (org B's contact with the same email produces no 409 for org A and isn't returned); `::test_same_email_two_orgs_no_duplicate_warning` |
| AC8 | `test_contacts_interface.py`: `get_or_create_by_email` reuses the oldest active match and never changes it; creates a client otherwise; `system_get_or_create_by_email` with org B never sees org A's contact; `assert_contacts_linkable` raises 404 for a foreign id and `contact_archived` for archived; `search_contact_ids`; `commit=False` leaves nothing after rollback |
| AC11 | `::test_get_contact_summaries_field_allowed` (Field ctx gets summaries incl. phone; archived included; foreign ids absent); `::test_get_contact_summaries_client_and_sub_denied` (`PermissionDeniedError`); service-layer isolation: add `ServiceOps.actions` entry calling `get_contact_summaries(ctx_A, [b_id])` and asserting B's id is absent |
| AC9 | FE `ContactList.test.tsx` (cards below md via a container class check; `tel:`/`mailto:` links); manual 375 px check recorded |
| AC10 | FE empty-state tests (no data; no match) |

**Risks / open questions:**
- The 409 body extends the standard envelope with `duplicates`. It still has the `error` key, so generic error handling keeps working; reviewer should confirm this is acceptable as the pattern for "warning" conflicts.
- Phone search is substring-based; formatting differences beyond digits-only are not normalized (fine for MVP).
- AC11 was added at the orchestrator's request to serve S1-009; product-manager should confirm the wording.

**Parallel build:** can be built in parallel with S1-008, S1-010, S1-011, S1-012, S1-013 (no shared files). Not with S1-003, S1-006 or S1-009, which consume this ticket's service interface (S1-009's frontend may start once this backend is merged and the client regenerated).

**Work split and order:**
1. backend-dev: migration, model, schemas, service (including the AC8 interface), router, registry entry, tests. Confirm `/openapi.json` shows `ContactDuplicateConflict`.
2. frontend-dev: `make gen-api`; routes, `features/contacts/*` including `ContactPicker`, tests.

---

## Build notes
*(backend-dev / frontend-dev)*

**Backend (backend-dev, 2026-12-12)**

Files: `backend/app/modules/contacts/{models,schemas,service,router}.py`; migration `backend/migrations/versions/20261213_c0a7a1c70001_contacts.py` (down_revision `60fe6178a92d`, add-only, `alembic check` clean, downgrade verified); tenancy section `backend/tests/tenancy/sections/contacts.py`; tests in `backend/tests/contacts/`. No shared files touched.

Interface implemented exactly as in the Technical approach (names, signatures, return types). Notes:
- `PossibleDuplicateError(ConflictError)` (code `possible_duplicate`, `.duplicates`) and `ContactArchivedError(BusinessRuleError)` (code `contact_archived`, 422) live in `service.py`.
- `get_or_create_by_email` / `system_get_or_create_by_email` take a transaction-scoped advisory lock on (organization, email), so concurrent calls create one contact (tested with real concurrent sessions). They validate input with the `ContactCreate` rules and raise 422 `BusinessRuleError` on bad email, blank or overlong name, or bad phone, so a caller (S1-006) should validate first for friendly errors. An existing contact is never modified.
- Deviation (small): the digits-only phone search form is only added when the query looks like a phone number (digits and phone punctuation only), so "john2" does not match everything containing a 2.
- Deviation (small): the name-or-company error on create is a field validator on `name` (declared after `company`), giving `details[].field = "body.name"`. On PATCH the merged-result check raises 422 `validation_error` with field `body.name`.
- `ContactUpdate.type` rejects explicit null (422).
- Router uses `response_model=ContactOut` on POST because it can also return the 409 `JSONResponse`; the 409 is documented as `ContactDuplicateConflict` in OpenAPI.

**API contract for frontend-dev:** operationIds `contacts_list_contacts` (GET /api/v1/contacts?q&type&cursor&limit, `ContactPage{items,next_cursor}`), `contacts_create_contact` (POST, 201 `ContactOut`, 409 `ContactDuplicateConflict{error{code:"possible_duplicate"},duplicates[ContactSummary]}`, 422), `contacts_get_contact`, `contacts_update_contact` (PATCH, only sent fields change, null clears), `contacts_archive_contact` (DELETE, 204). 403 for Field/Client/Sub, 404 for foreign or unknown ids (PATCH/DELETE of an archived contact is 404; GET still works with `archived: true`). Validation errors: `details[].field` is `body.<field>`; name-or-company error is on `body.name`.

**Review round 1 fixes (backend, backend-dev, 2026-12-12)**

Files: `backend/app/modules/contacts/schemas.py`, `backend/app/modules/contacts/service.py`, `backend/app/modules/orgs/service.py` (one new system function, appended), `backend/tests/contacts/test_contacts_api.py`, `test_contacts_search.py`, `test_contacts_interface.py`. No migration, no OpenAPI change (validators only; the generated client is unaffected).
- **B1:** the shared schema validator (`_blank_to_none`) now rejects control characters (Unicode `Cc`, NUL included) and lone surrogates (`Cs`, which can't be UTF-8 encoded for Postgres) with 422 `invalid_characters` / "Remove unsupported characters." on the field (`body.<field>`). Address and notes use a multi-line variant that keeps `\n`, `\r` and `\t`; name, company, email, phone and trade are single-line. The check runs after trimming, so leading/trailing whitespace is still trimmed, not rejected. `_clean_query` applies the same check to `q` (422, field `q`), which covers `GET /contacts?q=` and `search_contact_ids`. `_validated_new` reuses `ContactCreate`, so `get_or_create_by_email`, `system_get_or_create_by_email` and `create_linked_contact` all get the 422. Grep of the rest of the module found one more path: the list **cursor**'s sort name is decoded JSON from the client and went straight into the keyset comparison, so a cursor carrying `\u0000` would also have been a 500; it is now `invalid_cursor` (422). Other inputs are typed (UUIDs, the `type` literal, ints) and `jobs.py` is empty. Follow-up worth raising: `app.core.pagination.decode_cursor` accepts NUL for every module; this ticket only guards the contacts use.
- **A2:** `system_get_or_create_by_email` first calls the new `orgs.service.system_organization_is_active(db, organization_id)` and raises `NotFoundError("Organization not found.")` for an unknown or soft-deleted organization, instead of an `IntegrityError` 500. Contacts calls the orgs service (not its model), per the layering rule.
- **A3:** the contacts service module docstring, `_validated_new` and `system_get_or_create_by_email` now state that interface errors use contact field names with no `body.` prefix (`name`, `email`, `phone`, `type`; `q` for search) and callers re-map them. No behaviour change.
- **A4:** the name-or-company validator skips when `company` failed its own validation (it is then absent from `info.data`; an omitted company is present as its default `None`), so a 121-character company with a blank name reports only `body.company`. Both blank still gives `body.name`.
- **A8: not changed.** AC5 is about creating a contact, and the Technical approach puts the duplicate rule in `create_contact` only (`ContactUpdate` has no `confirm_duplicate`). A PATCH 409 would also need new frontend handling in the edit form. Left as the reviewer's advisory; if wanted, it should be a follow-up ticket for both backend and frontend.
- **Cursor guard moved to core (orchestrator request):** `app.core.pagination.decode_cursor` now raises `InvalidCursorError` (422 `invalid_cursor`) for any string value with NUL, another control character or a lone surrogate, for every module. Tab, newline and carriage return stay allowed, so a list sorted on multi-line text keeps paging. The contacts-specific cursor check was removed as redundant; its route tests stay (`test_contacts_search.py::test_bad_cursor_is_422`). New unit tests in `backend/tests/core/test_pagination.py`. This touches a shared core file (`app/core/pagination.py`).

**Frontend (frontend-dev, 2026-12-12)**

Files: `frontend/src/features/contacts/` (`ContactsPage`, `ContactList`, `ContactLinks`, `ContactForm`, `DuplicateContactDialog`, `ArchiveContactButton`, `NewContactPage`, `ContactDetailPage`, `ContactPicker`, `queries.ts`, `schemas.ts`, test helper `testData.ts`); new thin routes `routes/_builder/contacts/new.tsx` and `$contactId.tsx` (both `RequirePermission` on `contacts.manage`); regenerated `api/schema.d.ts` and `routeTree.gen.ts`. The S1-001 route file `contacts/index.tsx` is untouched. `app/placeholders.test.tsx`: removed the `/contacts` "coming soon" row (the screen is real now); the Field not-allowed row stays.

- `q` and `type` live in the URL (Zod-parsed inside `ContactsPage`, invalid values ignored); search box debounced 250 ms; type filter is a native `<select>`; list is cards below `md`, table from `md`, with `Load more`; "Add contact" header button is sticky.
- Create and edit share `ContactForm` (RHF + Zod mirror of AC2). A 409 `possible_duplicate` opens `DuplicateContactDialog` (Open link per duplicate, Save anyway resubmits with `confirm_duplicate: true`, Go back). Server 422 field errors map to plain wording (never raw validator text); other failures show a friendly alert and never a success toast.
- Detail page has Edit mode (PATCH) and Archive (alert dialog, DELETE); archived contacts are read-only; 404 shows "Contact not found".
- `ContactPicker` exported as specified (`{ kind: "existing", contact } | { kind: "new", name }`); needs `contacts.manage`. It uses `role="combobox"` on the input with `role="listbox"` / `role="option"` results and arrow/Enter keys.
- Deviation (small): the type selector is three native radio inputs styled as a segmented control (keyboard and screen-reader friendly), not a custom widget.
- Mobile 375 px: single column, `h-11` controls, 44 px links; not checked in a real browser (no browser available here), only by class assertions.

**Review round 1 fixes (frontend, frontend-dev, 2026-12-12)**
- A1: `features/contacts/mailto.ts` `mailtoHref` percent-encodes the local part and the domain separately (the `@` stays literal), so `a?cc=evil@x.com` becomes `mailto:a%3Fcc%3Devil@x.com`; `EmailLink` uses it; `PhoneLink` also encodes its digits-only value. The helper lives in its own file because the react-refresh lint rule forbids non-component exports from `ContactLinks.tsx`.
- A5: `ContactsPage` re-syncs the search box from the URL `q` when it changes from outside (for example the Contacts nav link); the debounce's own writes match the box and are ignored, so typing a trailing space is not reset.
- A6: Trade's 80-character limit moved into the schema `superRefine` and applies only when the type is not Client, so a hidden over-long Trade can't block submit (the payload already sends `trade: null` for clients).
- A7: `maxLength={100}` on the `ContactPicker` input (the list search box already had it; now tested).
- A9: new Playwright spec `e2e/tests/contacts.spec.ts` (desktop and 375 px mobile projects): sign up and create a company, see the empty state, create a subcontractor with long values, see it in the list, open it, and assert no horizontal overflow on each screen. First loads of routes compile on the dev server, so the spec allows 20 s on those assertions.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

**Backend (Docker, worktree S1-002):** `ruff check` and `ruff format --check` clean; `mypy app` clean (88 files); `mypy --explicit-package-bases -p tests.tenancy` clean; `pytest` 923 passed (new: `tests/contacts/` plus the `contact` tenancy resource, its 2 service actions and the POST scoped-route proof); `alembic downgrade 60fe6178a92d` then `upgrade head` then `alembic check` clean (no drift). Includes a real-concurrency test (6 parallel sessions create one contact).

**Frontend (Docker, worktree S1-002):** `npm test` 40 files, 365 tests passed (new: `schemas.test.ts`, `ContactsPage.test.tsx` for AC3/AC6/AC9/AC10, `ContactForm.test.tsx` for AC1/AC2/AC5, `ContactDetail.test.tsx` for AC4, `ContactPicker.test.tsx`); `npm run lint`, `typecheck`, `format:check` clean; `npm run check:api` "API client is up to date".

**Review round 1 fixes, backend (Docker, worktree S1-002):** `ruff check .` clean; `ruff format --check .` clean (185 files); `mypy app` clean (88 files); `mypy --explicit-package-bases -p tests.tenancy` clean (13 files); `pytest` **958 passed** (was 923; 35 new). New tests: B1 — 11 rows in `test_contacts_api.py::test_validation` (NUL in name, company, email, phone, trade, address, notes; BEL; newline in name; lone surrogate; ESC in notes), `::test_invalid_characters_error_shape_and_nothing_saved`, `::test_multiline_fields_keep_line_breaks_and_tabs`, `::test_update_rejects_invalid_characters` (8 PATCH cases, row unchanged), `test_contacts_search.py::test_query_with_control_characters_is_422` plus 2 NUL/surrogate cursors in `::test_bad_cursor_is_422`, `test_contacts_interface.py::test_get_or_create_rejects_control_characters` (5 cases, also `create_linked_contact`), `::test_system_get_or_create_rejects_control_characters` (5 cases), `::test_search_contact_ids_rejects_control_characters`; A2 — `::test_system_get_or_create_unknown_or_deleted_org_is_not_found`; A4 — `test_contacts_api.py::test_company_too_long_with_blank_name_reports_company_only`.

**Review round 1 fixes, frontend (Docker, worktree S1-002):** `npm test` 41 files, 372 tests passed (new: `ContactLinks.test.tsx` for A1, A5 test in `ContactsPage.test.tsx`, A6 in `schemas.test.ts` and `ContactForm.test.tsx`, A7 in `ContactPicker.test.tsx`); `npm run lint`, `typecheck`, `format:check` clean; e2e `tsc` clean. `docker compose --profile e2e run --rm playwright npx playwright test tests/contacts.spec.ts` (rate-limit keys cleared first): 2 passed (desktop-chromium and mobile-chromium 375 px, no horizontal overflow on the empty list, form, list and detail).

---

## Review
*(code-reviewer)*

**Round 1 (code-reviewer, 2026-12-12): CHANGES REQUESTED.** See [`docs/reviews/S1-002-review-1.md`](../reviews/S1-002-review-1.md). Re-ran in Docker: backend 923 passed, ruff and mypy clean; frontend 365 passed, lint, typecheck and `check:api` clean. Tenancy, permissions (all 5 routes, Field/Client/Sub 403), the get-or-create advisory lock, the 409 duplicate flow (own org only), archive handling, the service interface and AC coverage all check out.
- **B1 (blocking):** a NUL character (`\u0000`) in any text field or in `q` gets past validation and returns a 500 from Postgres instead of a 422 (verified on POST, PATCH and `GET ?q=`). It also reaches `system_get_or_create_by_email`, which the public form (S1-006) will use. Reject NUL in the schema types and in `_clean_query`, and add tests.
- 10 advisories (unencoded `mailto:`, `system_` variant with an unknown org gives 500, interface error field paths, a spurious name error next to company-too-long, search box not re-synced from the URL, hidden Trade still validated, no `maxLength` on the picker, no duplicate check on PATCH email, 375 px not browser-checked, AC11 PM confirmation).

**Round 2 (code-reviewer, 2026-12-12): APPROVE.** See [`docs/reviews/S1-002-review-2.md`](../reviews/S1-002-review-2.md). Re-ran in Docker at `f63c4ec`: backend 980 passed, ruff, format and mypy clean; frontend 41 files, 374 passed, lint, typecheck and `check:api` clean.
- **B1 closed.** A 43-case probe got 422s, never 500s, from NUL, C1 and lone-surrogate input on POST and PATCH (all 7 text fields), `q` (including raw invalid UTF-8 bytes), cursors, `get_or_create_by_email`, `system_get_or_create_by_email` and `create_linked_contact`. The core `decode_cursor` guard is correct: contacts is its only caller, and cursors the server issued still decode.
- A1, A2, A4–A7 and A9 are fixed and tested (the Playwright spec covers 375 px). A3 is documented. A8 (no duplicate warning on a PATCH email change) is accepted as out of scope for AC5 and can be a follow-up ticket. A10 (PM sign-off on AC11) is still open but doesn't block.
- 4 new advisories: the IDN domain is percent-encoded in `mailto`, a rare keystroke-drop race in the search box re-sync, the e2e sign-ups are nearing the per-IP rate limit, and a platform follow-up for NUL in older modules.
