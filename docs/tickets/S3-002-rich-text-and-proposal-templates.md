# S3-002: Rich text and proposal templates

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S3 / Phase 1 MVP build ("Win") |
| MVP module | M5 Proposals |
| Size | M |
| Dependencies | S3-001 |
| Branch | `ticket/S3-002-rich-text-and-proposal-templates` |

---

## User story
As an **owner or project manager**, I want **to write my standard intro, scope, exclusions, terms and payment schedule once, with formatting, and save them as templates**, so that **every new proposal starts from my own professional wording instead of a blank page**.

## Context
MVP spec M5: "rich-text intro, scope, exclusions, terms and payment schedule from saved templates", and `Template(kind[schedule|estimate|proposal])` in section 6 (Sprint 2 stores estimate templates; this ticket adds `kind = proposal`, the architect reconciles whether they share a store). The tech stack picks Tiptap. Rich text ends up in the builder editor, on the public client page and in the PDF, so it must be **sanitized on the server** and rendered from an allow-list; this ticket builds that once (editor, viewer, sanitizer, server HTML renderer) and S3-006 and S3-007 reuse it. Templates are copied into a proposal, never live-linked. Mission principle 7: an empty organization can add a ready-made starter template with one click.

## Acceptance criteria
- [ ] AC1: Editor. The editor offers bold, italic, bulleted and numbered lists, two heading levels, links and undo/redo; every button has an accessible name, the editor has an accessible label and is fully keyboard operable. Only `http`, `https` and `mailto` links are accepted. Text pasted from Word or Google Docs keeps headings, bold and lists and drops fonts, colors, tables and images.
- [ ] AC2: Viewer. Saved content renders read-only with the viewer component without creating an editable element (no `contenteditable` in the DOM).
- [ ] AC3: Server sanitizing. Content containing an unsupported node (script, iframe, image, table), inline style or event attribute, or a disallowed link scheme is cleaned by the shared sanitizer: unsupported parts are removed, readable text kept, one test per case. A section over 20,000 characters or nested deeper than 6 levels returns 422 naming the field; helpers `is_empty` and `to_plain_text` exist.
- [ ] AC4: Server rendering. Content renders to HTML for the PDF templates using only allow-listed tags, with all text escaped (a typed literal `<script>` appears escaped), and headings, lists and bold match the viewer's structure (golden tests).
- [ ] AC5: Templates. A user with `proposals.manage` can create a template with a name (required, up to 120 characters, unique per organization ignoring case; 422 naming the field if duplicate) and any of the four sections (intro, scope, exclusions, terms). Content passes through the sanitizer on save.
- [ ] AC6: Payment schedule on a template: rows with a label (up to 100 characters) and a percent with at most 2 decimals; when there are rows the percents must total exactly 100.00 (`33.33 + 33.33 + 33.34` accepted, `33.33 * 3` rejected with the current total in the message); an empty schedule is allowed.
- [ ] AC7: Default, edit, duplicate, archive. Exactly one default per organization (setting a new one unsets the old one atomically; a test with two concurrent requests ends with one default). Duplicate creates "Copy of ..." with a unique name. Archived templates leave pickers and are not hard-deleted.
- [ ] AC8: Starter template. With no templates, the list offers "Add the standard starter template", which creates one default template "Standard proposal" with generic text in all four sections and a 30/40/30 percent schedule, with a note to have an attorney review contract language. Pressing it twice creates one (second press is a no-op or friendly 409).
- [ ] AC9: Service interface for S3-006: read functions to list, get by id (archived included) and get the default template. No other module reads the template tables.
- [ ] AC10: Permissions: Owner and Project Manager manage templates; Office (`proposals.view`) can list and open them read-only (403 on writes); Field, Client and Sub get 403 and no settings entry.
- [ ] AC11: Tenancy: another organization cannot list, read, update, duplicate or archive these templates (404); the same name may exist in two organizations. The table is registered in the isolation registry (`proposals_templates` section) with get, list, update and delete tests.
- [ ] AC12: Mobile (375 px): toolbar scrolls inside itself with 44 px buttons, the template list becomes cards, schedule rows fit one column, and there is no horizontal page scroll. Empty state: "No templates yet" plus the starter prompt; a failed save keeps the user's text.

## Out of scope
- Applying a template to a proposal and saving a proposal as a template (S3-006).
- Images, tables, merge fields (client name) in text; estimate and schedule templates (Sprints 2 and 4); seeding templates by business type (M1, Sprint 6).

## Dependencies
- **Depends on:** S3-001.
- **Blocks:** S3-006, S3-007.
- **Can be built in parallel with:** S3-003, S3-004, S3-012.

---

## Technical approach
*(cto-architect)*

File ownership: `docs/architecture/sprint3-win-layout.md`. Owns `backend/app/core/richtext.py` (new), `backend/app/modules/proposals/templates/**`, `tests/tenancy/sections/proposals_templates.py`, `frontend/src/components/richtext/**`, `frontend/src/features/proposals/templates/**`, `frontend/src/features/proposals/ProposalsSubNav.tsx`.

**Store, decision:** proposal templates get their **own table** instead of sharing S2's estimate-template store. The shapes have nothing in common (rich-text sections and a percent schedule vs. priced lines with costs), and sharing would put cost data and client-facing text behind one permission. Spec §6 `Template(kind)` is a simplification.

**Rich text, decision: store structured JSON, not HTML.** Content is stored as the editor's ProseMirror/Tiptap JSON document. The server **re-builds** every document from an allow-list (unknown nodes, marks and attributes are dropped), so "sanitizing" is schema validation in pure Python and needs **no HTML sanitizer library** (no `nh3`, no DR). HTML is only ever produced by our own renderer, which escapes all text. The browser viewer renders the JSON into React elements (no `dangerouslySetInnerHTML`). Tiptap is already in the tech stack (§2), so the editor needs no DR either.

### Data (one add-only migration `…_proposal_templates`)
`proposal_templates`
| Column | Type / rule |
|---|---|
| `id` | UUID PK (uuid7) |
| `organization_id` | UUID NOT NULL FK `organizations.id` |
| `name` | `varchar(120) NOT NULL` |
| `intro`, `scope`, `exclusions`, `terms` | `jsonb NULL` (sanitized rich-text documents) |
| `schedule` | `jsonb NOT NULL default '[]'`: `[{"label": str, "percent": "33.33"}]` (percent as 2-decimal string; no money here) |
| `is_default` | `bool NOT NULL default false` |
| `starter_key` | `varchar(40) NULL` (`"standard_v1"` for the starter) |
| `created_by_user_id`, `updated_by_user_id` | UUID NULL |
| `created_at`, `updated_at`, `archived_at` | timestamps; `archived_at` = soft delete |

Indexes: `uq_proposal_templates_org_name` unique `(organization_id, lower(name)) WHERE archived_at IS NULL`; `uq_proposal_templates_org_default` unique `(organization_id) WHERE is_default AND archived_at IS NULL`; `uq_proposal_templates_org_starter` unique `(organization_id, starter_key) WHERE starter_key IS NOT NULL AND archived_at IS NULL`; `ix (organization_id, archived_at)`. No audit rows (not financial, signature or permission data); `updated_by` records authorship.

### Backend
**1. `core/richtext.py` (shared; S3-006, S3-007 and later daily logs use it).**
```python
MAX_TEXT_CHARS = 20_000; MAX_DEPTH = 6
RichTextDoc = dict[str, Any]
RichTextIn = Annotated[RichTextDoc | None, AfterValidator(_validate)]   # request type; errors are PydanticCustomError, so 422 names the field (e.g. body.scope)
def sanitize_doc(doc: Any) -> RichTextDoc          # rebuilds from the allow-list; raises RichTextError(code) for invalid/too_long/too_deep
def is_empty(doc: RichTextDoc | None) -> bool       # no text and no hard break
def to_plain_text(doc: RichTextDoc | None) -> str    # blocks joined by "\n"; list items "- " / "1. "
def render_html(doc: RichTextDoc | None) -> Markup   # markupsafe.Markup (Jinja2 dependency, nothing new)
```
- **Allow-list:** block nodes `doc`, `paragraph`, `heading` (attr `level` 2 or 3 only; 1 maps to 2, 4–6 map to 3), `bulletList`, `orderedList` (attr `start` int 1..9999), `listItem`; inline `text`, `hardBreak`; marks `bold`, `italic`, `link` (attr `href` only).
- **Cleaning rules (AC3):** `script`, `style`, `iframe`, `image`, `video`, `embed`, `object` nodes are dropped with their content; `table`, `blockquote`, `codeBlock` and any other unknown node are **unwrapped** (their text is kept as paragraphs); every attribute not listed (style, class, `on*` handlers, colors, fonts) is dropped; a `link` whose `href` (trimmed, at most 2000 chars) is not `http:`, `https:` or `mailto:` loses the mark but keeps its text; control characters other than tab are removed from text.
- **Limits:** the walk is iterative; input nested deeper than 50 levels is rejected before rebuilding (`rich_text_invalid`); after rebuilding, block depth > 6 gives 422 `rich_text_too_deep` and total text length > 20,000 gives 422 `rich_text_too_long` ("Keep this section under 20,000 characters"). A non-dict or non-`doc` root gives 422 `rich_text_invalid`. An empty document is stored as `NULL`.
- **Renderer (AC4):** `p`, `h2`, `h3`, `ul`, `ol start`, `li`, `br`, `strong`, `em`, `a href rel="noopener noreferrer nofollow"`; every text node passes through `markupsafe.escape`; output is deterministic (golden-file tests).

**2. Templates (`proposals/templates/`: `models.py`, `schemas.py`, `service.py`, `router.py`, `starter.py`).**
- Schemas: `TemplateScheduleRowIn{label: str (strip, 1..100), percent: PercentInput (S2 core/numbers) with le 100.00}`; `ProposalTemplateIn{name: str (strip, 1..120), intro/scope/exclusions/terms: RichTextIn, schedule: list[TemplateScheduleRowIn] (0..20)}` with a model validator: when rows exist, the `Decimal` sum must equal `100.00` exactly, else 422 field `body.schedule`, code `schedule_total_not_100`, message "Percentages add up to 99.99%; they must add up to 100%." (current total in the message). `ProposalTemplateOut{id, name, intro, scope, exclusions, terms, schedule: list[{label, percent: str}], is_default, is_starter, archived, updated_at, updated_by: PersonRef | None}`; `ProposalTemplateSummary{id, name, is_default, archived, sections_filled: list[str], schedule_row_count, updated_at}`; `StarterResult{template: ProposalTemplateOut, created: bool}`.
- Service (every function `ctx.require`s; reads `PROPOSALS_VIEW`, writes `PROPOSALS_MANAGE`):
```python
async def list_templates(db, ctx, *, include_archived: bool = False) -> list[ProposalTemplateSummary]   # default first, then lower(name)
async def get_template(db, ctx, template_id: UUID) -> ProposalTemplateOut       # archived included; foreign -> NotFoundError   (S3-006)
async def get_default_template(db, ctx) -> ProposalTemplateOut | None                                                         # (S3-006)
async def create_template(db, ctx, data: ProposalTemplateIn, *, commit: bool = True) -> ProposalTemplateOut                   # (S3-006 "Save as template")
async def update_template(db, ctx, template_id: UUID, data: ProposalTemplateIn) -> ProposalTemplateOut   # full replace; archived -> ConflictError
async def set_default(db, ctx, template_id: UUID) -> ProposalTemplateOut
async def duplicate_template(db, ctx, template_id: UUID) -> ProposalTemplateOut
async def archive_template(db, ctx, template_id: UUID) -> None                    # sets archived_at, clears is_default
async def add_starter_template(db, ctx) -> StarterResult
```
- **Duplicate names (AC5):** catch `IntegrityError` on `uq_proposal_templates_org_name` → `BusinessRuleError` field `body.name`, code `name_taken`, "A template named “X” already exists." **Duplicate (AC7):** "Copy of X", then "Copy of X (2)", "(3)"… (truncated to 120), chosen by checking existing lower-cased names; `is_default=false`.
- **Default (AC7):** `SELECT id FROM proposal_templates WHERE organization_id=:org AND archived_at IS NULL FOR UPDATE`, then `UPDATE … SET is_default = (id = :id)`, one commit. Two concurrent calls serialize on the row locks; the partial unique index is the backstop (an `IntegrityError` becomes 409 "Try again").
- **Starter (AC8):** `INSERT … ON CONFLICT ON CONSTRAINT uq_proposal_templates_org_starter DO NOTHING RETURNING id`; no row → return the existing one with `created=false` (200). If the name "Standard proposal" is taken by a user template, the starter is named "Standard proposal (starter)". It becomes default only if no default exists. Content lives in `starter.py` as constant documents: a friendly intro, a scope placeholder ("Describe the work…"), common exclusions (permits, hidden conditions, hazardous materials), terms (change orders in writing, warranty, payment terms) ending with "Have an attorney review this contract language before you use it.", schedule Deposit on signing 30.00 / At rough-in 40.00 / On completion 30.00.
- **Interface for S3-006 (AC9):** only `get_template`, `get_default_template`, `list_templates`, `create_template`. No other module reads `proposal_templates`.

**Endpoints** (`templates/router.py`, tag `proposals`; function names prefixed `template_`):
| Method, path | Body | Response | Permission |
|---|---|---|---|
| `GET /api/v1/proposal-templates` | query `include_archived` | `list[ProposalTemplateSummary]` | `PROPOSALS_VIEW` |
| `POST /api/v1/proposal-templates` | `ProposalTemplateIn` | 201 `ProposalTemplateOut` | `PROPOSALS_MANAGE` |
| `GET /api/v1/proposal-templates/{id}` | | `ProposalTemplateOut` | `PROPOSALS_VIEW` |
| `PUT /api/v1/proposal-templates/{id}` | `ProposalTemplateIn` | `ProposalTemplateOut` | `PROPOSALS_MANAGE` |
| `POST /api/v1/proposal-templates/{id}/default` | | `ProposalTemplateOut` | `PROPOSALS_MANAGE` |
| `POST /api/v1/proposal-templates/{id}/duplicate` | | 201 `ProposalTemplateOut` | `PROPOSALS_MANAGE` |
| `DELETE /api/v1/proposal-templates/{id}` | | 204 (archive) | `PROPOSALS_MANAGE` |
| `POST /api/v1/proposal-templates/starter` | | 201 / 200 `StarterResult` | `PROPOSALS_MANAGE` |

### Frontend
- **Packages** (frontend-dev, in the `web` container): `@tiptap/react`, `@tiptap/pm`, `@tiptap/starter-kit`, `@tiptap/extension-link` (tech stack §2 "Tiptap").
- `components/richtext/RichTextEditor.tsx` (default export, **lazy-loaded** via `React.lazy` so public pages never load Tiptap): props `{ id: string; label: string; value: RichTextDoc | null; onChange(doc: RichTextDoc | null): void; error?: string; describedBy?: string; toolbar?: "full" | "basic" }` (default `"full"`; `"basic"` shows only Bold, Italic, Bulleted list, Numbered list, Undo and Redo, for S4-012 daily-log notes; the extensions and sanitizer are the same in both modes, so pasted headings or links in basic mode are still allowed and cleaned by the same rules). StarterKit configured with only paragraph, heading `levels: [2, 3]`, bold, italic, bullet/ordered lists, hard break and history (everything else disabled); Link with `protocols: ["http","https","mailto"]`, `autolink: false`, `openOnClick: false`, and a `validate` that refuses other schemes. Because only these extensions exist, pasted Word/Google Docs HTML keeps headings, bold and lists and loses fonts, colors, tables and images (AC1). Toolbar `role="toolbar"` with `aria-label="Formatting"`, buttons Bold, Italic, Heading, Subheading, Bulleted list, Numbered list, Link, Undo, Redo, each `aria-label` + `aria-pressed`, `size-11`, toolbar scrolls inside itself (`overflow-x-auto`). The editable element gets `aria-label={label}`, `aria-multiline="true"`, `aria-describedby`. Link button opens a small popover with a URL field validated by the same scheme rule ("Use a link starting with https://, http:// or mailto:").
- `components/richtext/RichTextView.tsx`: renders the JSON with plain React elements (same allow-list; unknown nodes render their text), no `contenteditable` (AC2). `components/richtext/types.ts`: `RichTextDoc` type and `richTextDocSchema` (Zod, structural), `isEmptyDoc()`.
- `features/proposals/ProposalsSubNav.tsx`: links "Proposals" (`/proposals`) and "Templates" (`/settings/proposal-templates`), row of links `min-h-11`; rendered by this page and by S3-006's list.
- `features/proposals/templates/`: `api.ts` (keys `["org", orgId, "proposal-templates", ...]`; mutations invalidate that prefix), `ProposalTemplatesPage.tsx` (replaces the S3-001 placeholder: table at `md+`, cards below; default badge; "Show archived" switch; row menu Edit, Set as default, Duplicate, Archive with confirmation; managers only), `TemplateEditorDialog.tsx` (full-screen `Sheet` below `md`, dialog above; RHF + Zod; name, four `RichTextEditor`s, `PercentScheduleEditor`; read-only `RichTextView` for Office), `PercentScheduleEditor.tsx` (rows label + S2 `PercentInput`, add/remove/reorder with buttons, running total "Total 99.99% (must be 100%)", sums with integer hundredths from the strings, never floats), empty state "No templates yet" + "Add the standard starter template" (managers) per AC8/AC12. A failed save keeps the form values and shows the server error (AC12).

### Security and tenancy
- Rich text is rebuilt from an allow-list on the server before it is stored; HTML is produced only by `render_html` (escaped) and the React viewer (no raw HTML). Links get `rel="noopener noreferrer nofollow"`.
- Every query filters `organization_id = ctx.organization_id`; foreign ids give 404. Writes require `proposals.manage` (route and service); reads `proposals.view`.

### Tests to write
| AC | Tests |
|---|---|
| AC1 | FE `RichTextEditor.test.tsx` (buttons have names and `aria-pressed`; keyboard shortcuts Ctrl+B/I; link with `javascript:` refused; paste of a Word-like HTML fixture keeps h2/strong/ul and drops `<table>`, `<img>`, `style`, `font`) |
| AC2 | FE `RichTextView.test.tsx` (no `[contenteditable]` in the DOM; renders headings, lists, links with rel) |
| AC3 | `tests/core/test_richtext.py`: one test each for script node, iframe, image, table (text kept), inline style attr, `onclick` attr, `javascript:`/`data:`/relative href (text kept, mark removed), 20,001 chars → 422 naming `body.intro`, depth 7 → 422, `is_empty`, `to_plain_text` |
| AC4 | `test_richtext.py::test_render_golden` (fixture doc → exact HTML file), `::test_text_escaped` (`<script>` → `&lt;script&gt;`), structure parity with `RichTextView` (shared fixture JSON used by the FE test) |
| AC5 | `tests/proposals/templates/test_templates_api.py::test_create_and_sanitized`, `::test_name_required_and_120`, `::test_duplicate_name_case_insensitive_422` |
| AC6 | `::test_schedule_33_33_33_34_ok`, `::test_schedule_99_99_rejected_with_total`, `::test_empty_schedule_ok`, `::test_percent_three_decimals_rejected`; FE `PercentScheduleEditor.test.tsx` |
| AC7 | `::test_single_default_concurrent` (two sessions, `asyncio.gather` on two templates → exactly one default), `::test_duplicate_copy_names`, `::test_archive_hides_from_list_keeps_row` |
| AC8 | `::test_starter_twice_creates_one`, `::test_starter_content_and_schedule`, `::test_starter_name_collision` |
| AC9 | `test_templates_interface.py` (`get_template` returns archived; `get_default_template` none/one) |
| AC10 | `test_templates_permissions.py` (Owner/PM write; Office reads, 403 on each write; Field/Client/Sub 403); FE: Office sees no write controls; Field gets `NotAllowedPage` |
| AC11 | `sections/proposals_templates.py`: resource `proposal_template` (api list, get, update `PUT` with a valid body, delete; `actions=(ApiAction("POST /api/v1/proposal-templates/{id}/default"), ApiAction("POST /api/v1/proposal-templates/{id}/duplicate"))`; service get/list); `SCOPED_ROUTES` for `POST /api/v1/proposal-templates` and `POST …/starter` (proof `test_templates_isolation.py::test_created_in_caller_org_only`); `::test_same_name_two_orgs` |
| AC12 | FE `ProposalTemplatesPage.test.tsx` (cards below md, empty state and starter button, failed save keeps text); manual 375 px check |

### Risks and open questions
1. Tiptap's StarterKit version decides which extensions must be disabled; frontend-dev records the exact configuration in Build notes and the paste test guards it.
2. Heading levels are stored as 2 and 3 so a proposal's own title stays the only `h1`.

### Work split and order
1. backend-dev: `core/richtext.py` + tests first (S3-006 and S3-007 import it), then the templates table, service, router, starter content, tenancy section, tests; `make gen-api`.
2. frontend-dev: rich-text editor and viewer (can start in parallel against the JSON shape above), then the templates screens.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
