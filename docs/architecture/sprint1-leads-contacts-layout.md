# Sprint 1: Contacts and Leads, module layout and file ownership

*cto-architect, 2026-12-12; aligned with the final S1-001 design. Applies to S1-002 .. S1-007.*

The goal is that S1-004, S1-005, S1-006 and S1-007 can be built in parallel without two branches editing the same file. S1-001 provides the shared wiring (module routers, the public-router mount, core helpers, registry sections, nav, shared frontend pieces). S1-003 lays down the leads **slots** (stub files) that later tickets fill. After S1-003 merges, each slot file belongs only to the ticket named below.

## Backend

```
backend/app/modules/contacts/            # package + router.py created by S1-001; S1-002 fills models/schemas/service/router
backend/app/modules/leads/               # package created by S1-001; S1-003 owns the files at this level
  models.py        # Lead, LeadContact, LeadStatusChange; at the bottom imports the sub-package models:
                   #   from app.modules.leads.activity import models as _activity_models   # noqa: F401
                   #   from app.modules.leads.lead_forms import models as _lead_form_models  # noqa: F401
  schemas.py service.py router.py options.py
  activity/        # S1-003 creates __init__.py, models.py (docstring only), router.py (`router = APIRouter(tags=["leads"])`) -> S1-005
  lead_forms/
    __init__.py public_router.py   # created by S1-001 (stub, mounted at /api/v1/public without CSRF) -> filled by S1-006
    models.py router.py            # stubs created by S1-003
    models.py core.py public_schemas.py public_service.py public_router.py   # S1-006
    router.py schemas.py service.py                                         # S1-007
```

- S1-001 includes every module router **without a prefix**; `leads/router.py` (S1-003) **includes the sub-routers first** (`activity.router`, `lead_forms.router`), then declares its own `/leads...` routes.
- Sub-resources use their own top-level paths (`/lead-activities/{id}`, `/lead-follow-ups/{id}`, `/lead-forms/{id}`), so nothing can be shadowed by `/leads/{lead_id}`.
- Route function names are unique within the module (operation IDs are `{tag}_{function}`).
- S1-004 adds **no backend code** (the board uses the S1-003 list endpoint).
- Shared helpers come from S1-001 and are not copied: `core/money.MoneyInput`, `core/pagination` (`CursorPage`, `encode_cursor`, `decode_cursor`, `CursorParam`, `LimitParam` max 100), `orgs.service.list_team_members / get_team_member / get_display_names / get_org_timezone / org_today`.
- **Cross-module write composition (Sprint 1 convention):** a service function another module calls inside its own transaction takes `commit: bool = True`; the caller passes `False` and commits once.
- **System functions** (no `TenantContext`, prefixed `system_`, documented) are allowed only where no user exists (the public lead form). Their `organization_id` comes from a server-resolved record, never from request input.

## Tenant-isolation registry (S1-001 section files)

One section file per ticket area under `backend/tests/tenancy/sections/`, auto-discovered; each exports `RESOURCES`, `GLOBAL_TABLES`, `GLOBAL_ROUTES`, `SCOPED_ROUTES`:
`contacts.py` (S1-002), `leads_core.py` (S1-003), `leads_activity.py` (S1-005), `leads_public_form.py` (S1-006), `leads_form_settings.py` (S1-007).
Use `ApiAction`/`ServiceOps.actions` for `{id}`-addressed action routes, `ScopedRoute(route, proof)` for creates and aggregates, `RecordRef` for nested paths. Several resources may share a table, so no ticket edits another ticket's section.

## Frontend

S1-001 route files are thin and render a feature component; later tickets replace the **feature component**, not the route file.

```
frontend/src/features/contacts/ContactsPage.tsx    # S1-001 placeholder -> S1-002 (+ rest of features/contacts/, incl. ContactPicker)
frontend/src/routes/_builder/contacts/new.tsx, $contactId.tsx       # S1-002
frontend/src/features/leads/LeadsPage.tsx          # S1-001 placeholder -> S1-003
frontend/src/features/leads/                       # S1-003 (options.ts, viewPreference.ts, LeadsSubNav.tsx, list, form, detail)
  slots/LeadTimelineSlot.tsx                       # stub (returns null) -> S1-005
  slots/LeadFollowUpSlot.tsx                       # stub -> S1-005
  slots/LeadCardBadgeSlot.tsx                      # stub -> S1-005 (rendered by the list card and the S1-004 board card)
  board/BoardPage.tsx                              # PlaceholderPage stub by S1-003 -> S1-004 (+ rest of board/)
  activity/FollowUpsDuePage.tsx                    # PlaceholderPage stub by S1-003 -> S1-005 (+ rest of activity/)
  form-settings/LeadFormSettingsPage.tsx           # PlaceholderPage stub by S1-003 -> S1-007 (+ rest of form-settings/)
frontend/src/routes/_builder/leads/new.tsx, $leadId/index.tsx, $leadId/edit.tsx,
                                   board.tsx, follow-ups.tsx, website-form.tsx   # S1-003 (thin: RequirePermission + feature component)
frontend/src/features/public-lead-form/            # S1-006 (no imports from builder features except leads/options.ts)
frontend/src/routes/f/$publicKey.tsx               # S1-006 (public, outside _builder)
```

Shared pieces from S1-001 (use, don't copy): `RequirePermission`, `NotAllowedPage`, `PlaceholderPage`, `EmptyState`, `LoadMoreButton`, `lib/money.ts` (`formatMoney`, `moneyInputSchema`), `lib/pagination.ts` (`cursorPageParams`, `flattenPages`), `features/team/useTeamMembers` and `TeamMemberSelect`, the shadcn components it adds. Pickers use native `<select>` (no `cmdk`/combobox).

## Generated and shared files

Merge rules are in S1-001 ("Ownership map and merge rules"): regenerate `schema.d.ts`/`routeTree.gen.ts` on conflict, rebase Alembic `down_revision` onto the single head. `vercel.json`: S1-006 adds only its own `/f/(.*)` entry.
