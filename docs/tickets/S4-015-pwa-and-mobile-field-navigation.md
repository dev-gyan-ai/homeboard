# S4-015: PWA polish: installable app, bottom navigation and one-handed quick add

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S4 / Phase 1 MVP build ("Plan and build") |
| MVP module | PWA polish (roadmap Sprint 4), M7, M8, M9 |
| Size | M |
| Dependencies | S0-005, S0-011, S4-001; quick-add flows need S4-010, S4-011, S4-012 |
| Branch | `ticket/S4-015-pwa-and-mobile-field-navigation` |

---

## User story
As a **superintendent with one hand on the phone**, I want **to add the app to my home screen, and use a bottom bar with a "+" button to post a log, add a punch item or task, or take a photo from any screen**, so that **the things I do twenty times a day take two taps**.

## Context
Tech stack: an installable PWA (`vite-plugin-pwa`); roadmap Sprint 4 "mobile PWA polish"; mission principle 2 and Phase 1 exit criterion 2 (every field workflow one-handed on a phone). **Offline use is out of scope** (Phase 6). To keep tenant data safe on shared phones, the service worker caches only the **app shell**, never API responses, photos or signed links. Two halves: A (installability, no S4 dependency, can start on day 1) and B (bottom bar and quick add, after the task and log flows exist). It adds no new data.

## Acceptance criteria
**A. Installable app**
- [ ] AC1: A web app manifest is served with name "HomeBoard", short name, start address, standalone display, theme and background colors, icons at 192 and 512 px and a maskable icon; an installability check (Lighthouse or equivalent) passes in an automated test or documented run.
- [ ] AC2: On Android Chrome and other Chromium browsers the user menu shows "Install app" when offered and hides it once installed. On iPhone Safari a dismissible hint explains "Share, then Add to Home Screen", shown at most once every 30 days and never when already installed.
- [ ] AC3: A service worker precaches the static app shell only; caches contain no `/api` responses, signed storage links, uploaded files or user data (checked by a test or inspection); after sign-out nothing user-specific remains in anything the service worker owns.
- [ ] AC4: A new deployment shows "A new version is available. Refresh" when the user is online; the user in the middle of a form is never reloaded automatically; stale files are not served indefinitely.
- [ ] AC5: Offline shows a friendly "You're offline. Reconnect to continue" screen, queues nothing, and failed saves or uploads due to no connection say the same.
- [ ] AC6: The service worker, manifest and icons are served with correct headers and scope from `vercel.json` (worker not cached long, assets cached) without loosening the content security policy beyond what the worker needs; the existing header tests still pass; sign-in, camera and file uploads and the portal route trees work with the worker active (smoke test on a production build in Docker).
- [ ] AC7: The installed app opens at the Dashboard (signed in) or sign-in, respects safe-area insets and has no horizontal scroll at 375 px.

**B. Bottom bar and quick add**
- [ ] AC8: Below 768 px a signed-in builder user sees a bottom bar with the navigation items flagged `mobilePrimary` (S4-001: Dashboard, Projects, Schedule, My Tasks) filtered by permission, plus "More" opening the existing menu sheet; the active item is marked; at 768 px and wider the sidebar is unchanged and no bar shows. Client and Sub never see the builder bar.
- [ ] AC9: A centre "+" button (shown if the user holds `daily_logs.manage`, `tasks.manage` or `files.manage`) opens a sheet with the actions the user may use: **+ Log**, **+ Punch item** (camera first), **+ Task**, **Take photo**. Office sees only "Take photo"; with no allowed action the "+" is hidden.
- [ ] AC10: From inside a project the sheet uses that project; elsewhere it first asks for a project in a searchable list of the user's visible projects (Field: assigned only), preselecting the last used. With no projects: "Create a project first" (link for `projects.manage`); a Field user with none: "You haven't been added to any projects yet."
- [ ] AC11: Each action goes straight to its flow: + Log opens the S4-012 form (`?new=true`) with camera options; + Punch item opens the camera then the S4-011 punch sheet; + Task opens the S4-010 quick-add; Take photo opens the camera and uploads to the project's files with progress and confirmation. With a project already chosen, each takes no more than three taps after the "+".
- [ ] AC12: One-handed: all bar and sheet targets are at least 44 px, primary buttons of these flows sit in the lower half of the screen, the bar respects safe-area insets and never covers content or a form's Save button (it hides while an input is focused), and works in landscape.
- [ ] AC13: Accessibility: the bar is a labelled navigation landmark, "+" has an accessible name, the sheet traps focus and closes with Escape or a tap outside, and the current page is announced.
- [ ] AC14: Tenancy: the project picker lists only the organization's projects the user can see; the bar and sheet offer only routes the user may use.
- [ ] AC15: Automated tests at 375 x 812 show a Field user completing "+ Log" and "+ Punch item" with no horizontal scroll.

## Out of scope
- Offline reading, writing or queueing, background sync, push notifications, app-store packaging.
- Desktop sidebar changes, tablet layout, swipe gestures, voice input.
- Client and sub portal navigation or branding (Sprints 5 and 6).

## Dependencies
- **Depends on:** S0-005, S0-011 (frontend skeleton, Vercel headers); S4-001 (`mobilePrimary` flag). Half B also needs S4-010, S4-011 and S4-012 (flows and `?new=true` entry points), S1-011 (photo upload).
- **Blocks:** S4-016 (mobile e2e uses "+ Log"; manifest smoke check).
- **Can be built in parallel with:** every other S4 ticket. Half A edits build config, `index.html`, public assets and the `vercel.json` header entries only; half B edits only the shell bottom bar and quick-add sheet.

---

## Technical approach
*(cto-architect)*

Service worker per **DR-0016** (app shell precache only, prompt-to-update, no runtime caching; narrows the tech stack's "offline read cache"). **Owns.** Half A: `frontend/vite.config.ts` (PWA plugin block), `frontend/index.html`, `frontend/public/icons/**`, `frontend/src/main.tsx` (one import line), `frontend/src/components/pwa/**` (fills the S4-001 stubs `InstallAppMenuItem`, `AppUpdatePrompt`, `OfflineNotice`; new `pwaStore.ts`, `IosInstallHint.tsx`), the network-error branch of the S0-005 API error helper (`frontend/src/lib/api/errors.ts` or wherever S0-005 normalizes errors; no other S4 ticket edits it), `frontend/scripts/postbuild-checks/service-worker.mjs` (run by S4-001's CI step), `e2e/tests/pwa.spec.ts`. Half B: `components/layout/MobileBottomBar.tsx` (S4-001 stub), `components/quick-add/**`, `e2e/tests/mobile-quick-add.spec.ts`. `vercel.json` headers and CSP were already added by S4-001; this ticket only verifies them (AC6).

**Data / migrations:** none.

**Backend (module, services, endpoints, permissions, jobs):** none. backend-dev adds a `web-preview` service to `docker-compose.yml` under the `e2e` profile (`npm run build && npm run preview -- --host 0.0.0.0 --port 4173`, proxying `/api` to `api`) so Playwright can test the production build with the worker active (AC6).

**Frontend (routes, screens, components, API calls):**

*Half A: installable app.*
- `vite.config.ts`: `VitePWA({strategies: "generateSW", registerType: "prompt", injectRegister: false, manifest: {name: "HomeBoard", short_name: "HomeBoard", start_url: "/", scope: "/", display: "standalone", theme_color, background_color, icons: [192, 512, 512 maskable] from /icons/}, workbox: {globPatterns: ["**/*.{js,css,html,ico,png,svg,woff2}"], navigateFallback: "index.html", navigateFallbackDenylist: [/^\/api\//], runtimeCaching: [], cleanupOutdatedCaches: true, clientsClaim: false, skipWaiting: false}})` (AC1, AC3).
- `index.html`: `<meta name="theme-color">`, `<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">`, `<link rel="apple-touch-icon" href="/icons/apple-touch-icon-180.png">`, `apple-mobile-web-app-capable`/title. Icons: static PNGs (192, 512, 512 maskable with safe zone, 180 Apple) committed, designed from the existing logo (no generator tool).
- `components/pwa/pwaStore.ts` (tiny external store with `useSyncExternalStore`): imported once from `main.tsx`, it (1) captures `beforeinstallprompt` (prevents the mini-infobar, keeps the event) and `appinstalled`, (2) registers the worker with `registerSW({immediate: true, onNeedRefresh, onOfflineReady})` from `virtual:pwa-register` (so the sign-in page and portals also register), (3) calls `registration.update()` hourly and on `visibilitychange` to visible (stale files are not served indefinitely, AC4), (4) tracks `navigator.onLine` with `online`/`offline` events.
- `InstallAppMenuItem` (user menu, AC2): shows "Install app" only while a deferred prompt exists and `display-mode: standalone` does not match; click calls `prompt()`; hidden after `appinstalled`. `IosInstallHint` (rendered inside `InstallAppMenuItem`'s slot area of the shell): only on iOS Safari (`/iPad|iPhone|iPod/` plus touch and not `navigator.standalone`), a dismissible banner "Install HomeBoard: tap Share, then Add to Home Screen"; dismissal stored in `localStorage["hb.iosInstallHint.dismissedAt"]` and not shown again for 30 days.
- `AppUpdatePrompt` (AC4): when `needRefresh`, a persistent toast "A new version is available. Refresh" (only while online); Refresh calls `updateServiceWorker(true)`. Nothing reloads by itself; dirty forms keep their own leave guards (S4-012, S4-004), which the reload triggers.
- `OfflineNotice` (AC5): while offline, a full-width banner (and, for a navigation that fails to load data, the page body) "You're offline. Reconnect to continue". The API error helper maps a fetch `TypeError` / `navigator.onLine === false` to error code `offline` with the same message, so failed saves show it; S1-011's `putToStorage` network failure shows it through the same helper. Nothing is queued.
- AC7: `start_url: "/"` is the existing auth redirect (Dashboard when signed in, sign-in otherwise); the shell uses `env(safe-area-inset-*)` padding on header and bar.

*Half B: bottom bar and quick add.*
- `MobileBottomBar.tsx` (rendered by the AppShell slot, only in the `_builder` tree, so Client/Sub never see it, AC8): below 768 px (`md:hidden`), fixed bottom `<nav aria-label="Main">` with the `nav.ts` items where `mobilePrimary` is true filtered by the same permission rule as the sidebar (Dashboard, Projects, Schedule, My Tasks), a centre "+" (`aria-label="Quick add"`, 56 px) when the user holds any of `daily_logs.manage`, `tasks.manage`, `files.manage`, and "More" opening the existing S0-005 mobile menu sheet; active item from the router location with `aria-current="page"`. Height 64 px + `env(safe-area-inset-bottom)`; renders an in-flow spacer of the same height so content and sticky Save buttons are never covered; hides (translate out) while an `input`, `textarea`, `select` or `contenteditable` has focus (`focusin`/`focusout` on `document`); landscape keeps the same bar (AC12).
- `components/quick-add/QuickAddSheet.tsx` (bottom `Sheet`, Radix focus trap, Escape and outside tap close, AC13): project context from `useParams({strict: false}).projectId` when inside a project; otherwise `ProjectPicker.tsx` at the top: searchable list from the generated `GET /api/v1/projects` (server already limits Field to team projects; active projects only), preselecting `localStorage["hb.quickAdd.lastProject." + orgId]` if still in the list; empty texts per AC10 ("Create a project first" link for `projects.manage`; Field: "You haven't been added to any projects yet."). Actions (each 56 px rows in the lower half, shown only with the permission, AC9):
  - **+ Log** (`daily_logs.manage`) → `navigate({to: "/projects/$projectId/daily-logs", search: {new: true}})`.
  - **+ Punch item** (`tasks.manage`) → S4-011's `PunchCaptureButton` (a `<label>` around the capture input, so the tap itself opens the camera), then S4-011's `PunchSheet` rendered in this host; toast with "View" to the Tasks tab.
  - **+ Task** (`tasks.manage`) → `/projects/$projectId/tasks?new=task` (S4-010 focuses the quick-add input).
  - **Take photo** (`files.manage`) → `<label>` with `<input type="file" accept="image/*" capture="environment">`; upload through S1-011's upload flow (intent → `putToStorage` with progress toast → complete), confirmation "Photo added to Files" with "View".
  With a project known, each action is one tap after "+" (Log, Task) or one tap plus the camera shutter (Punch, Photo), within the three-tap rule (AC11).
- The `QuickAddSheet` is mounted by `MobileBottomBar`; no route files change.

**Security and tenancy:**
- No API responses, signed links, uploads or user data in any cache (no runtime caching; cross-origin requests untouched); the only persisted values are two `localStorage` keys (hint dismissal date, last project id per organization), which hold no tenant content and are validated against the visible project list before use (AC3, AC14).
- The project picker uses the server's visible-project list; actions are permission-gated in the UI and enforced again by each endpoint.
- CSP stays as set by S4-001 (`worker-src 'self'`, `manifest-src 'self'`, `media-src` storage origin); nothing loosened.

**Tests to write (mapped to ACs):** Vitest next to components; Playwright on the `web-preview` build.
| AC | Tests |
|---|---|
| AC1 | `pwa.spec.ts::manifest_fields_and_icons_load` (name, short name, start URL, display, colors, 192/512/maskable icons return 200 PNG), `::worker_registered_and_controls_page`; documented Chrome DevTools installability run in Test evidence (Lighthouse 12 removed its PWA category) |
| AC2 | `InstallAppMenuItem.test.tsx` (hidden without prompt, shown with, hidden after `appinstalled` and in standalone); `IosInstallHint.test.tsx` (iOS only, 30-day suppression, never when standalone) |
| AC3 | `scripts/postbuild-checks/service-worker.mjs` (CI after build): generated `sw.js` has no runtime routes except the navigation fallback, denylist includes `/api/`, every precache URL is a same-origin static asset; `pwa.spec.ts::caches_hold_only_static_assets_after_api_use_and_sign_out` (enumerate `caches.keys()` and entries) |
| AC4 | `AppUpdatePrompt.test.tsx` (prompt on `needRefresh`, only online, Refresh calls `updateServiceWorker(true)`, no auto reload); `pwaStore.test.ts` (update on visibility change) |
| AC5 | `pwa.spec.ts::offline_banner_and_failed_save_message` (`context.setOffline(true)`); API error helper unit test for the `offline` mapping |
| AC6 | existing `vercel.json` header tests (S0-011, extended by S4-001) pass; `pwa.spec.ts::sign_in_upload_and_portal_route_with_worker_active` (sign in, upload a file, open a portal route path) |
| AC7 | `pwa.spec.ts::start_url_redirects` (signed in → Dashboard, signed out → sign-in); 375 px no horizontal scroll |
| AC8 | `MobileBottomBar.test.tsx` (items by permission, active item `aria-current`, hidden at ≥ 768 px, not rendered in portal trees) |
| AC9 | `QuickAddSheet.test.tsx` role matrix: Owner/PM/Field all four; Office only Take photo; a role with none → no "+" |
| AC10 | in-project uses that project; elsewhere picker with search and last-used preselect (stale id ignored); empty texts per role |
| AC11 | action navigation targets and `search`; punch and photo inputs have `capture`/`accept`; tap counts asserted in `mobile-quick-add.spec.ts` |
| AC12, AC13 | 44 px targets, bar hides on input focus, spacer present, landscape viewport; nav landmark label, "+" name, focus trap and Escape (RTL + axe check with `vitest-axe` if already in S0-005, else role queries) |
| AC14 | picker lists exactly the API's projects (mock includes none of another org); actions hidden without permission |
| AC15 | `e2e/tests/mobile-quick-add.spec.ts` at 375 x 812, Field user: "+ Log" posts a log with a photo (`setInputFiles` on the camera input); "+ Punch item" creates a punch task with a photo; `document.documentElement.scrollWidth <= 375` on each screen |

**Risks / open questions:**
1. iOS ignores `beforeinstallprompt`, hence the hint; iOS also limits service-worker storage and may evict it, which is harmless for an app-shell-only cache.
2. `capture` is honoured on phones only; desktop gets the file picker (expected).
3. The location of S0-005's error helper is assumed; the developer edits whichever single file normalizes API errors and notes it in Build notes.

**Work split and order:** Half A (day 1, after S4-001): 1) backend-dev: `web-preview` compose service. 2) frontend-dev: plugin config, `index.html`, icons, PWA store and slots, offline mapping, `service-worker.mjs` check, `pwa.spec.ts`. Half B (after S4-010, S4-011 part B and S4-012 merge): frontend-dev only: bottom bar, quick-add sheet, picker, tests. **Parallel with** every other S4 ticket (disjoint files).

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
