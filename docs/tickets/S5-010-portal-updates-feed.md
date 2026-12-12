# S5-010: Client portal Updates feed (shared daily logs and photos)

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S5 / Phase 1 MVP build ("Change and track") |
| MVP module | M13 Client portal (reads M8 daily logs) |
| Size | M |
| Dependencies | S5-001, S5-002, S4 daily logs, S1-011/S1-012 files |
| Branch | `ticket/S5-010-portal-updates-feed` |

---

## User story
As a **homeowner**, I want **a feed of the daily updates and photos my builder shares**, so that **I can see progress without calling the site**.

## Context
M13 Updates feed: "shared daily logs and photos"; M8: "Shared logs appear in the client portal feed." **Interfaces assumed from S4:** `daily_logs.service.list_visible_logs(ctx, project_id, audience="client", cursor=...)` returning date, author first name, notes, weather summary, work completed and the photo references of logs with `visible_to_client` on; delays and crew details only if S4 marks them client-safe (never internal notes). Photos are served through signed links only, issued by the files service under the S1-012 sharing rule: **a photo is shown only if its log is shared and the file itself passes the client sharing rule**; the architect may adjust if S4 defines photos on a shared log as shared with it (open question).

## Acceptance criteria
- [ ] AC1: Given a client linked to the project, when they open Updates, then they see shared daily logs newest first as cards: date, short author name, notes, weather summary and a photo strip; "Load more" fetches older updates (cursor pagination).
- [ ] AC2: Given a log that is not shared, then neither its text nor its photos appear anywhere in the response (sentinel test), and unsharing a log removes it from the feed on next load.
- [ ] AC3: Given a photo, when tapped, then it opens large in a viewer with a close button, and the image URL is a short-lived signed link; a photo whose file is not shareable under the files rule returns 404. A link issued to a client for project A does not open a file of project B.
- [ ] AC4: Given a shared log, then the response contains no internal-only fields (internal notes, crew cost, vendor names, sub company names unless S4 marks them client-safe); the S5-001 helper passes.
- [ ] AC5: Given thumbnails, then they are used in the feed with the original loaded only in the viewer, and each image has alt text built from the log date and caption (or "Photo from <date>").
- [ ] AC6: Permissions and tenancy: only a linked client (404 otherwise), builder roles 403, another organization 404; routes are in the portal registry and the `portal_updates.py` tenancy section.
- [ ] AC7: Mobile and accessibility: single column at 375 px, photo viewer usable with one hand (swipe or buttons, 44 px), focus trapped in the viewer and returned on close, keyboard operable, no serious automated accessibility violations (WCAG 2.1 AA).
- [ ] AC8: Empty and edge cases: no shared logs shows "No updates yet. Your builder will share progress here."; a log with no photos shows text only; a log with 30 photos shows the first 6 with "+24 more" opening the viewer.

## Out of scope
- Client comments or reactions on updates (the Messages tab, S5-008, is the channel), downloading all photos, videos (shown as a file link only if S4 supports them).
- Posting or editing logs (S4).

## Dependencies
- **Depends on:** S5-001, S5-002, S4 (daily logs and visibility), S1-011 and S1-012 (signed downloads and the sharing rule).
- **Blocks:** S5-015, S5-016.
- **Can be built in parallel with:** S5-008, S5-009 and the budget and change-order tracks.

---

## Technical approach
*(cto-architect)*

Owns: `portal/tabs/updates/**`, `portal/sections/updates.py`, section `portal_updates.py`, `features/portal/updates/**`. No migration. Routes use `CurrentPortalProject`.

**Photo rule (answers the Context's open question):** S4-011/S4-012 define daily-log photos as attachments shared **exactly when their log is shared** (S4-012 AC9/AC13). The portal follows S4's rule rather than adding a second per-file condition, so a builder who shares a log never has to also share each photo. A photo is served only if (a) its log is currently client-visible via the S4 audience read and (b) the file belongs to that log and project and is not removed. PM to confirm (risk 1).

### Backend (`portal/tabs/updates/`)
```python
async def list_updates(db, pctx, *, cursor: str | None, limit: int = 10) -> PortalUpdatePage
async def get_photo_link(db, pctx, *, log_id: UUID, photo_id: UUID, variant: Literal["thumb", "full"]) -> SignedLinkOut
class PortalUpdateOut(BaseModel):
    id: UUID; log_date: date; author_name: str            # first name only ("Mike")
    notes_text: str | None                                 # plain text
    weather_summary: str | None                            # e.g. "Sunny, 72°F" from S4's stored snapshot
    work_completed: str | None
    photos: list[PortalPhotoOut]                           # all photos (ids, captions); thumbnails URLs only for the first 6
    photo_count: int
class PortalPhotoOut(BaseModel): id: UUID; caption: str | None; alt: str; thumbnail_url: str | None; width: int | None; height: int | None
```
- Source (S4-012): `daily_logs.service.list_logs_for_audience(db, pctx.tenant, *, project_id, audience=Audience.CLIENT, cursor, limit) -> CursorPage[AudienceLogOut]` and `get_log_for_audience(db, pctx.tenant, *, log_id, audience=Audience.CLIENT) -> AudienceLogOut` (`AudienceLogOut{id, project_id, log_date, author_short_name, notes, notes_text, work_completed, weather_summary, has_delays, delay_reason, photos: [{file_id, caption (always None in S4), kind, taken_at}], media}`; never crew, flags or history). The portal maps an explicit field list into `PortalUpdateOut` (`author_name = author_short_name`, `notes_text`, `weather_summary`, `work_completed`, photos from `photos`; `kind == "video"` entries become file rows); no S4 object is passed through.
- Notes: S4 already returns `notes_text` (S3 `core.richtext.to_plain_text(doc)`); the portal uses it, so no builder HTML is rendered.
- Alt text: S4 has no captions, so `"Photo from <Mar 3, 2027>"` (org-local), numbered when a log has several ("Photo 2 of 5 from Mar 3, 2027") (AC5); `caption` stays in the schema for later.
- Thumbnails: `files.service_shared_links.get_shared_file_refs` (S5-001) returns `thumbnail_url` for the first 6 photos per log; the full image is fetched only when opened.
- Photo link: `get_log_for_audience` (not shared, other project or org → 404) → the photo id must be in that log's photo list → `files.service_shared_links.sign_shared_file(project_id=pctx.project_id, file_id, inline=True)` (`variant="thumb"` signs the thumbnail key when present). Every failure is the same 404 (AC3).
- Videos (S4-011 allows them) appear as a file row with a download link, no player.
- Photo rule check: S4's `list_attachments_for_audience` semantics (attachments visible exactly when their parent is shared) are what `get_log_for_audience` already applies; the link endpoint relies on it.

**Endpoints** (tag `portal`; prefix `/api/v1/portal/orgs/{organization_id}/projects/{project_id}`):
| Method, path | Query | Response |
|---|---|---|
| `GET …/updates` | `cursor`, `limit ≤ 20` | `PortalUpdatePage` (newest first) |
| `GET …/updates/{log_id}/photos/{photo_id}/link` | `variant=thumb|full` | `SignedLinkOut` |

### Frontend (`features/portal/updates/`)
- `UpdatesTab.tsx`: `useInfiniteQuery` (key `["portal", orgId, "projects", projectId, "updates"]`), `UpdateCard` (`article` with `h3` date, author, weather, notes with `whitespace-pre-wrap`, work completed), `PhotoStrip` (first 6 thumbnails as 44 px+ buttons with `alt`, "+24 more" button opening the viewer at photo 7), "Load more", empty state from AC8.
- `PhotoViewer.tsx`: shadcn `Dialog` (focus trapped, focus returned to the tapped thumbnail, `Esc` closes), full image fetched through the link endpoint on open (and the neighbors prefetched), Previous/Next 44 px buttons plus left/right arrow keys and horizontal swipe (pointer events, no library), close button top-right, "3 of 30" text, image `alt` from the API. Links expire after 5 minutes; on image `error` the viewer re-requests the link once.

### Security and tenancy
Visibility decided by S4's audience functions on every request; photo ids validated against the shared log, then signed by the files module scoped to the portal project; explicit projection; plain-text notes. Seeder `daily_logs.py` (S5-001) provides unshared logs with sentinel notes and photos, and shared logs with sentinel internal notes and crew.

### Tests to write (`backend/tests/portal/tabs/`)
| AC | Tests |
|---|---|
| AC1 | `test_updates.py::test_shared_logs_newest_first`, `::test_cursor_paging` |
| AC2 | `::test_unshared_log_absent` (sentinel text and photo id), `::test_unshare_removes_on_next_load` |
| AC3 | `::test_photo_link_for_shared_log`, `::test_photo_of_unshared_log_404`, `::test_photo_of_other_log_404`, `::test_project_a_link_cannot_open_project_b_file`, `::test_identical_404` |
| AC4 | `test_updates_client_safe.py` (`assert_client_safe` with `client_world`) |
| AC5 | `::test_alt_text_date_and_position`, `::test_only_six_thumbnails_signed` |
| AC6 | section `portal_updates.py` (`PORTAL_ROUTES` with proofs above); access tests (unlinked 404, builder 403, other org 404) |
| AC7 | FE `PhotoViewer.test.tsx` (focus trap and return, arrow keys, buttons, Esc), `vitest-axe`; S5-015 Playwright at 375 px |
| AC8 | FE `UpdatesTab.test.tsx` (empty state, text-only log, 30 photos → 6 + "+24 more") |

### Risks / open questions
1. **Photo rule:** adopted S4's "shared with the log" rule. If the PM wants the stricter "and the file's own flag", the change is one extra `visible_to_audience` check in `get_photo_link` and the list filter.
2. AC5 mentions captions; S4 has none yet, so alt text uses the date and position until captions exist.

### Work split and order
1. backend-dev: service, router, section, tests. 2. frontend-dev: `make gen-api`, tab, cards, strip, viewer, tests.
**Parallel with:** S5-002, S5-003, S5-005, S5-008, S5-009.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
