# S0-005: Frontend skeleton with route trees and generated API client

| Field | Value |
|---|---|
| Status | done |
| Sprint / Phase | S0 / Phase 0 Foundation |
| MVP module | Groundwork |
| Size | M |
| Dependencies | S0-003, S0-004 |
| Branch | `ticket/S0-005-frontend-skeleton` |

---

## User story
As a **developer**, I want **a React app with routing for the three portals, a styled component base and a typed API client generated from the backend**, so that **screens can be built against the real API contract**.

## Context
Roadmap Phase 0 "Frontend skeleton"; tech-stack §2. Three separate route trees (builder app, client portal, sub portal) exist from day one because the portals are a core promise. The first visible slice is a status page showing the API health result through the generated client.

## Acceptance criteria
- [ ] AC1: Given the stack is up, when opening `http://localhost:5173/`, then the builder app shell loads with no console errors.
- [ ] AC2: Three route trees exist, each with its own layout and placeholder home: builder (`/`), client portal (`/portal`), sub portal (`/sub`). An unknown path shows a "page not found" screen with a link home. The Vite dev server (and later Vercel) falls back to `index.html` for deep links.
- [ ] AC3: A typed API client is generated from the backend's OpenAPI with one command (`make gen-api`). The generated output is committed.
- [ ] AC4: A diff check command (for example `make check-api`) regenerates the client and fails if the working tree changes. A test proves it fails when the backend schema changes without regeneration.
- [ ] AC5: The builder home shows a "System status" card that calls `/api/health` through the generated client and TanStack Query. It shows "Connected" when ok, and an error state with a retry button when the API is down.
- [ ] AC6: Tailwind and shadcn/ui are set up with at least Button, Input, Card and a toast component in use. Brand colors come from CSS variables (so the client portal can later be re-themed).
- [ ] AC7: TypeScript strict mode is on and `any` is blocked by lint. `npm run lint`, `prettier --check` and `tsc` pass in the container.
- [ ] AC8: Vitest with React Testing Library runs in the container (`make test-web`) with tests for the status card (success and error states) and for the not-found route.
- [ ] AC9: The layout is usable at 375 px width: no horizontal scroll, tap targets at least 44 px, shell navigation collapses to a mobile pattern. A test or documented check at 375 px width covers this.
- [ ] AC10: A global error boundary shows a friendly message rather than a blank page, and reports to Sentry only if a DSN is configured.

## Out of scope
- Login, sign-up and organization screens (S0-006 and S0-007).
- PWA/service worker setup (Phase 1, Sprint 4 polish).
- Playwright end-to-end tests (S0-010 adds the first one).

---

## Technical approach
*(cto-architect)*

**Data / migrations:** none.

**Backend (module, services, endpoints, permissions, jobs):** no new endpoints. The page uses `GET /api/health` from S0-004 (`HealthResponse`, with 503 on a degraded database) and the `ErrorResponse` component.

**Frontend (routes, screens, components, API calls):** this replaces the S0-003 placeholder.

*Packages* (current majors, exact versions locked in `package-lock.json`):
- **Runtime:** `react@19`, `react-dom@19`, `@tanstack/react-router`, `@tanstack/react-query`, `openapi-fetch`, `@sentry/react`, `tailwindcss@4`, `@tailwindcss/vite`, and what the shadcn CLI pulls in (`class-variance-authority`, `clsx`, `tailwind-merge`, `lucide-react`, `@radix-ui/*`, `sonner`, `tw-animate-css`).
- **Dev:** `vite`, `@vitejs/plugin-react`, `@tanstack/router-plugin`, `openapi-typescript`, `typescript`, `vitest`, `jsdom`, `@testing-library/react`, `@testing-library/jest-dom`, `@testing-library/user-event`, `eslint`, `typescript-eslint`, `eslint-plugin-react-hooks`, `eslint-plugin-react-refresh`, `globals`, `prettier`.
- React Hook Form and Zod come with the first form (S0-006). Run every npm or shadcn command in the container (for example `docker compose run --rm web npx shadcn@latest add button input card sonner sheet`).

*Layout*
```
frontend/
  index.html                 # <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
  vite.config.ts             # plugins: tanstackRouter({ target: "react", autoCodeSplitting: true }), react(), tailwindcss();
                             # alias "@" -> src; server config from S0-003 (host, 5173, /api proxy, polling); `test` block for Vitest
  tsconfig.json  tsconfig.app.json  tsconfig.node.json      # strict, noUncheckedIndexedAccess, noUnusedLocals; node config covers scripts/*.mjs with checkJs
  eslint.config.js           # flat config: typescript-eslint strictTypeChecked + react-hooks + react-refresh;
                             # "@typescript-eslint/no-explicit-any": "error"; ignores dist, src/api/schema.d.ts, src/routeTree.gen.ts
  .prettierrc.json  .prettierignore   # ignore the same generated files
  components.json            # shadcn config (Tailwind v4, alias @/components, css src/styles/globals.css)
  scripts/
    openapi.mjs              # fetchSchema(url, {retries=30, delayMs=2000}), generateTypes(schema) -> string, isFresh(generated, existing) -> boolean
    gen-api.mjs              # fetch -> generate -> write src/api/schema.d.ts
    check-api.mjs            # fetch -> generate -> compare to the committed file; on drift print "API client is stale: run `make gen-api` and commit" and exit 1
    openapi.test.ts  __fixtures__/openapi.sample.json
  src/
    main.tsx                 # initSentry(); <AppErrorBoundary><QueryClientProvider><RouterProvider/></QueryClientProvider></AppErrorBoundary>
    router.tsx               # createRouter({ routeTree, context: { queryClient }, defaultNotFoundComponent: NotFoundPage, defaultErrorComponent: RouteErrorFallback })
    routeTree.gen.ts         # generated by the router plugin; committed; excluded from lint and format
    routes/
      __root.tsx             # createRootRouteWithContext<{ queryClient: QueryClient }>(); <Outlet/> + <Toaster/>
      _builder.tsx           # pathless layout -> <BuilderShell><Outlet/></BuilderShell>
      _builder/index.tsx     # "/" -> BuilderHome (SystemStatusCard)
      portal.tsx             # layout -> <PortalShell>
      portal/index.tsx       # "/portal" placeholder home
      sub.tsx                # layout -> <SubShell>
      sub/index.tsx          # "/sub" placeholder home
    api/
      schema.d.ts            # GENERATED by `npm run gen:api` (header comment: do not edit), committed
      client.ts              # export const api = createClient<paths>({ baseUrl: globalThis.location.origin, fetch: (req) => globalThis.fetch(req) })
      errors.ts              # ApiError (status, code?, message, requestId?, body: unknown); unwrap({data, error, response})
    features/system/
      useHealth.ts           # useQuery({ queryKey: ["system","health"], queryFn: () => api.GET("/api/health") -> data | throw ApiError })
      SystemStatusCard.tsx
    components/
      ui/                    # shadcn: button, input, card, sonner, sheet
      layout/BuilderShell.tsx  PortalShell.tsx  SubShell.tsx  NavLinks.tsx
      AppErrorBoundary.tsx  RouteErrorFallback.tsx  NotFoundPage.tsx
    lib/sentry.ts            # initSentry(): only if import.meta.env.VITE_SENTRY_DSN; reportError(err, info?): captureException only when enabled
    lib/utils.ts             # cn()
    styles/globals.css
    test/setup.ts  test/render.tsx      # jest-dom; console.error/warn fail the test; renderRoute(path) with createMemoryHistory and a fresh QueryClient (retry: false)
    vite-env.d.ts            # ImportMetaEnv { readonly VITE_SENTRY_DSN?: string }
```

*Conventions this ticket fixes:*
- **API calls go only through `api` from `src/api/client.ts`**, wrapped in TanStack Query hooks under `src/features/<area>/`. The client's `fetch` is late-bound to `globalThis.fetch`, so tests stub `fetch` directly; no MSW or other mock library is needed. `baseUrl` is the page origin (same-origin, so cookies just work; this also gives absolute URLs under jsdom). The paths in the schema already include `/api`.
- `unwrap()` returns `data` or throws `ApiError`. For an envelope body it parses `error.code`, `error.message` and `error.request_id`. Other bodies (for example the 503 `HealthResponse`) stay on `body`.
- Route trees: builder at `/` (pathless `_builder` layout), client portal at `/portal`, sub portal at `/sub`. Each has its own shell component; later screens go under the matching folder. Unknown paths render `NotFoundPage` ("Page not found", plus a link to `/`) through `defaultNotFoundComponent`. Vite serves `index.html` for deep links by default (`appType: "spa"`); Vercel's fallback rewrite is S0-011.
- **Theming:**
  - `globals.css` holds `@import "tailwindcss"; @import "tw-animate-css";`, `:root { --brand: …; --brand-foreground: …; --primary: var(--brand); --primary-foreground: var(--brand-foreground); …the other shadcn tokens }` and `@theme inline { --color-primary: var(--primary); … }`.
  - Components use only semantic classes (`bg-primary`, `text-primary-foreground`), never raw colors.
  - `PortalShell`'s root element carries `data-area="portal"`. Builder branding will later set `--brand` there with inline style variables (AC6).
- **Tap targets:** change the shadcn `button` sizes so `default` is `h-11` and `icon` is `size-11`, and `input` is `h-11` (44 px). Don't add smaller sizes for touch UI.
- **BuilderShell:**
  - at `md` (768 px) and up: a left sidebar with `NavLinks`, and a top bar holding the product name and a disabled search `Input` ("Search (coming soon)");
  - below `md`: a top bar with a menu `Button` (`aria-label="Open menu"`) that opens a shadcn `Sheet` with the same `NavLinks`;
  - `main` uses `min-w-0` and the page has no fixed widths (no horizontal scroll at 375 px);
  - `NavLinks` holds "Home"; in `import.meta.env.DEV` only, it also shows the links "Client portal (preview)" and "Sub portal (preview)".
- **PortalShell / SubShell:** a simple header and a centered `main` (`max-w-3xl`, `px-4`).

*SystemStatusCard (AC5).* A `Card` titled "System status", with the result in `role="status" aria-live="polite"`.
- **Loading:** "Checking…".
- **Success** (`data.status === "ok"`): "Connected", plus "API v{version}".
- **ApiError with status 503:** "API is up but the database is unavailable", plus a **Retry** button.
- **Network error or other status:** "Can't reach the API", plus **Retry**.
- Retry calls `refetch()`. If it fails again, show `toast.error("Still can't reach the API")` (sonner, so the toast is in use).

*Error boundary (AC10).*
- `AppErrorBoundary` is a class component around the whole app. Its fallback says "Something went wrong" and has a **Reload** button; `componentDidCatch` calls `reportError`.
- `RouteErrorFallback` (the router's `defaultErrorComponent`) renders the same message and calls `reportError`.
- `reportError` calls `Sentry.captureException` only when `initSentry()` actually ran (a DSN is set).

*package.json scripts:*
- `dev`: `vite`; `build`: `tsc -b && vite build`;
- `test`: `vitest run`; `test:watch`: `vitest`;
- `lint`: `eslint . --max-warnings=0`; `typecheck`: `tsc -b --noEmit` (or `tsc -p tsconfig.app.json --noEmit && tsc -p tsconfig.node.json --noEmit`);
- `format`: `prettier --write .`; `format:check`: `prettier --check .`;
- `gen:api`: `node scripts/gen-api.mjs`; `check:api`: `node scripts/check-api.mjs`.

*How `npm run gen:api` reaches the API.*
- `docker compose run --rm web npm run gen:api` runs in a `web` container on the compose network. It starts `api` (through `depends_on`) if it isn't running.
- `scripts/gen-api.mjs` fetches `process.env.OPENAPI_URL` (default `http://api:8000/openapi.json`, set in compose), retrying for up to 60 s while `api` boots. It then runs `openapiTS(schema)` + `astToString()` from `openapi-typescript` with default options, prepends the header, and writes `src/api/schema.d.ts` with LF line endings.
- `check:api` does the same in memory and compares it byte-for-byte with the committed file. This is what `make check-api` and CI run (S0-010).
- The schema is only served in `local`/`test`, which is exactly where generation happens. Hidden dev routes don't affect the output.

**Security and tenancy:**
- No secrets in the frontend: only `VITE_SENTRY_DSN`, which is public by design.
- No hand-written `fetch` calls to `/api` (CLAUDE.md rule 5); the late-bound `fetch` inside `client.ts` is the client's transport, not a hand-written call.
- Portal and sub route trees are separate from the start, so builder-only components are never imported into them.
- No data is shown yet.

**Tests to write (mapped to ACs):**

| AC | Test |
|---|---|
| AC1 | `test/setup.ts` fails any test that logs `console.error`; manual check of the browser console at http://localhost:5173 (recorded) |
| AC2 | `routes.test.tsx`: `/` renders the BuilderShell, `/portal` the PortalShell heading, `/sub` the SubShell heading; `not-found.test.tsx`: `/does-not-exist` shows "Page not found" and a link to `/` |
| AC3 | `make gen-api` produces `src/api/schema.d.ts` containing `"/api/health"` (recorded); file committed |
| AC4 | `scripts/openapi.test.ts`: generating from the fixture, then adding a property to the fixture schema, makes `isFresh(newGenerated, committed)` return false; unchanged gives true; plus a recorded run of `make check-api` failing after a backend schema edit without regeneration |
| AC5 | `SystemStatusCard.test.tsx`: 200 shows "Connected"; a rejected fetch shows "Can't reach the API" and Retry; clicking Retry after the stub switches to 200 shows "Connected"; 503 shows the database-unavailable message |
| AC6 | the card and shell use `Button`, `Input`, `Card` and sonner; `theme.test.tsx` checks that `--primary` resolves from `--brand` in `globals.css` (or a review check) |
| AC7 | `make lint-web` passes (lint, typecheck, `format:check`); the ESLint config contains `no-explicit-any: error` |
| AC8 | `make test-web` runs everything above |
| AC9 | `BuilderShell.test.tsx`: the menu button has an accessible name and opens the nav Sheet; Button and Input default classes include `h-11`; a documented manual check at 375 px in device mode (no horizontal scroll, menu works), with a screenshot noted in Build notes. Playwright viewport tests arrive in S0-010 |
| AC10 | `AppErrorBoundary.test.tsx`: a throwing child shows "Something went wrong"; `@sentry/react` mocked, `captureException` not called without a DSN and called when enabled |

**Risks / open questions:**
- `routeTree.gen.ts` and `schema.d.ts` are generated and committed. They must stay excluded from ESLint and Prettier, or the hooks will flap.
- `check:api` needs a running, migrated `api`. CI must bring the stack up first (S0-010).
- Tailwind v4 and the current shadcn CLI change config file names (no `tailwind.config.js`). Follow the shadcn Vite + Tailwind v4 setup.

**Work split and order:** 1) backend-dev (small, first): enable the Makefile targets `test-web`, `gen-api`, `check-api`, `lint-web` and the web half of `fmt`; confirm that `/openapi.json` exposes `HealthResponse` and `ErrorResponse` as named components. 2) frontend-dev: everything else in this section, then run `make gen-api` and commit the generated client.

---

## Build notes
*(backend-dev / frontend-dev)*

**frontend-dev (2026-12-12)**
- Stack: React 19, TanStack Router (file routes, autoCodeSplitting) and Query, openapi-fetch, Tailwind 4, hand-written shadcn-style Button/Input/Card/Sheet/sonner (the CLI was not run; files follow its new-york output with 44px sizes), Sentry gated on VITE_SENTRY_DSN.
- Client generated from the running api: src/api/schema.d.ts (contains /api/health, HealthResponse, ErrorResponse, system_get_health). scripts/{openapi,gen-api,check-api}.mjs as designed.
- S0-003 advisory A2 fixed: src/main.ts (hand-written fetch to /api/health) deleted; the only fetch reference left is the late-bound transport in src/api/client.ts.
- Deviations: (1) tsconfig is two files (tsconfig.json for src, tsconfig.node.json for config/scripts) instead of three; typecheck/build run tsc -p on each rather than tsc -b. (2) @vitejs/plugin-react pinned to 5.x because 6.x needs Vite 8 and S0-003 ships Vite 7. (3) shadcn components written by hand, not via the CLI. (4) Extra src/components/ErrorFallback.tsx shared by AppErrorBoundary and RouteErrorFallback. (5) The 375 px check is a unit-level check only (menu button + Sheet, h-11 classes); the manual device-mode screenshot was not taken (no browser available to this agent): please verify at 375 px.
- Makefile targets (test-web, gen-api, check-api, lint-web) were not touched; they call the npm scripts above.

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

**frontend-dev, all in Docker:** `npm run lint` clean (--max-warnings=0, strictTypeChecked, no-explicit-any error); `npm run typecheck` clean; `npm run format:check` clean; `npm test` 8 files / 24 tests pass; `npm run build` OK; `npm run gen:api` wrote schema.d.ts from http://api:8000/openapi.json; `npm run check:api` printed "API client is up to date", then after adding a property to schema.d.ts printed "API client is stale: run `make gen-api` and commit" (exit 1), and passes again after restoring. Dev server after `docker compose restart web`: healthy, / and /portal serve index.html, /src/main.tsx 200, /api/health proxied OK. `docker compose run --rm --no-deps api python -m devtools.smoke`: 11/11.

| AC | Evidence |
|---|---|
| AC1 | setup.ts fails any test that logs console.error/warn; dev server serves the app (no in-browser console check possible for this agent) |
| AC2 | routes.test.tsx, not-found.test.tsx |
| AC3 | gen:api run above; schema.d.ts committed to the tree |
| AC4 | scripts/openapi.test.ts (3 tests) plus the recorded check:api failure |
| AC5 | SystemStatusCard.test.tsx (6 tests: 200, network error + Retry recovery, retry toast, 503, other status, request path) |
| AC6 | theme.test.ts; Button, Input, Card, sonner and Sheet are used |
| AC7 | lint, typecheck, format:check |
| AC8 | npm test |
| AC9 | BuilderShell.test.tsx (menu button name, sheet opens/closes, h-11/size-11); manual 375 px check still to do |
| AC10 | AppErrorBoundary.test.tsx (fallback shown; Sentry not called without DSN, called with DSN) |

---

## Review
*(code-reviewer)*

Orchestrator verification (2026-12-12): lint, typecheck, format:check, `npm test` (8 files, 24 tests), build and `check:api` all green in Docker. AC9 and AC1 checked in a real browser at 375x812 (mobile emulation): no horizontal overflow (scrollWidth 375), the "Open menu" button opens the navigation sheet (Home, Client portal, Sub portal), the status card shows "Connected · API v0.1.0", and the console has no errors or warnings. Makefile targets `lint`, `lint-web`, `test-web`, `gen-api`, `check-api` and the frontend half of `fmt` enabled.

**code-reviewer, round 1 (2026-12-12): CHANGES REQUESTED.** 1 blocking finding, 5 advisory. See [S0-005-review-1.md](../reviews/S0-005-review-1.md).
- B1: `unwrap()` (`src/api/errors.ts:45`) treats a non-2xx response with an empty body as success, because openapi-fetch returns `error: undefined` for `Content-Length: 0`. Branch on `response.ok` and add a test.
- Rule 5 (generated client only), strict typing (no `any`), Sentry gating, the three route trees, the stale-client check and all the Build-notes deviations are fine.

Orchestrator follow-up (2026-12-12, light review per Fast track): B1 fixed (`unwrap` uses `response.ok`; an empty-body 502 throws `ApiError` 502, with a test) and A1, A2, A3, A5 fixed; A4 corrected. Verified by the orchestrator in Docker: lint, typecheck, format:check, 9 files / 30 tests, build and check:api green.
