# Review: S0-005, round 1

| Field | Value |
|---|---|
| Verdict | CHANGES REQUESTED |
| Branch / commit | `ticket/S0-005-frontend-skeleton` (uncommitted working tree) |
| Reviewed | 2026-12-12 |
| Checks run | Orchestrator ran lint, typecheck, format:check, `npm test` (8 files, 24 tests), build and `check:api` in Docker (all green), plus a 375 px browser check. Reviewer reproduced B1 in the `web` container against the installed `openapi-fetch@0.17.0`: a non-ok response with `Content-Length: 0` gives `{ error: undefined, data: undefined, response.ok: false }`. |

Light (fast-track) review, single round. Scope: generated-client usage, strict typing, error-envelope handling, the Sentry init, the route trees, the stale-client check and the Build-notes deviations.

## Blocking findings
| # | File:line | Problem | Failure scenario | Suggested fix |
|---|---|---|---|---|
| B1 | `frontend/src/api/errors.ts:45` | `unwrap()` decides success with `result.error === undefined`. For a non-2xx response with an empty body (`Content-Length: 0`, and not chunked), openapi-fetch returns `{ error: undefined, response }` (`node_modules/openapi-fetch/dist/index.mjs:179-181`; reproduced in the container). `unwrap` then returns `undefined` cast to `D` instead of throwing `ApiError`. | A gateway or proxy 502/504 with an empty body, or any future endpoint returning a bare 401/403/404/409, is treated as success. For queries, TanStack Query v5 then fails with a generic "data is undefined" error (not an `ApiError`, so the status and code are lost) and logs to the console. For mutations, which S0-006 onward will add through this same helper, a failed write looks successful and the UI reports success. This is the shared primitive every feature will use. | Branch on the HTTP status: `if (result.response.ok) return result.data as D;`, and build the `ApiError` from `response.status` otherwise (with `body: result.error`, which may be `undefined`). Add a test in `errors.test.ts`: `unwrap({ error: undefined, response: new Response(null, { status: 502 }) })` throws an `ApiError` with status 502. (Type `FetchResult` so that `error` may be `undefined` on the error branch.) |

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `frontend/src/features/system/SystemStatusCard.tsx:27` | `dbDown = error ? … : true`: with no error and no `ok` data, the card claims "API is up but the database is unavailable". This is only reachable through B1 or a hypothetical 200 + `degraded`, but defaulting to "Can't reach the API" (`false`), or explicitly checking `data?.status === "degraded"`, is more honest. |
| A2 | `frontend/src/features/system/SystemStatusCard.tsx:16` | `isPending \|\| isFetching` replaces "Connected" with "Checking…" on every background refetch (TanStack's default `refetchOnWindowFocus`), so the card flickers when the tab is focused. Use `isPending`, plus `isFetching` only while in the error state (that is, during Retry). |
| A3 | `frontend/src/lib/sentry.ts:9` | Init is correctly gated on the DSN, and `sendDefaultPii` defaults to false, so no PII is sent today. Before S0-006 adds magic links: set `sendDefaultPii: false` explicitly and add a `beforeSend`/`beforeBreadcrumb` that strips query strings and fragments from URLs, so tokens can't leak via breadcrumbs or `request.url`. Also set `environment` (from `import.meta.env.MODE`). |
| A4 | ticket header | The ticket's Branch field says `ticket/S0-005-frontend-skeleton-and-api-client`, but the working branch is `ticket/S0-005-frontend-skeleton`. Align one with the other before the PR. |
| A5 | `frontend/src/components/AppErrorBoundary.test.tsx:44-52` | `vi.unstubAllEnvs()` runs at the end of the test body, so a failing assertion leaves the env stubbed. Move it to `afterEach`. |

Deviations in Build notes, all accepted:
1. Two tsconfig files instead of three: fine, because both are strict and the scripts get `checkJs`.
2. `@vitejs/plugin-react` 5.x: correct for Vite 7.
3. shadcn components written by hand: acceptable, since `components.json` is present, there are no raw colors and the 44 px sizes are in place.
4. Shared `ErrorFallback`: fine.
5. The 375 px check was done by the orchestrator in a real browser.

Rule checks, all clean:
- No `any`, `eslint-disable` or `@ts-` in `src`/`scripts`; `no-explicit-any: error` is set with `strictTypeChecked`.
- The only `fetch` in `src` is the late-bound transport in `src/api/client.ts`; the old `src/main.ts` hand-written call is gone.
- `scripts/openapi.mjs` fetches the OpenAPI document over the compose network (tooling, not app code).
- No secrets. `VITE_SENTRY_DSN` is public by design.
- Three separate route trees with their own shells. Portal and sub shells import no builder components. `data-area="portal"` is present for re-theming.
- `check:api` compares byte for byte with CRLF normalisation, and a missing file counts as stale.

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | `test/setup.ts` fails the test on console.error/warn; orchestrator checked the browser console |
| AC2 | yes | `routes.test.tsx`, `not-found.test.tsx`; SPA fallback via Vite `appType: "spa"` default |
| AC3 | yes | `gen:api` run recorded; `schema.d.ts` contains `/api/health`, `HealthResponse`, `ErrorResponse` |
| AC4 | yes | `scripts/openapi.test.ts` plus the recorded `check:api` failure |
| AC5 | yes | `SystemStatusCard.test.tsx` (200, network error + retry, toast, 503, 500) |
| AC6 | yes | `theme.test.ts`; Button, Input, Card, Sheet and sonner are in use |
| AC7 | yes | lint, typecheck and format:check are green |
| AC8 | yes | `make test-web` → `npm test` |
| AC9 | yes | `BuilderShell.test.tsx` plus the orchestrator's 375 px browser check |
| AC10 | yes | `AppErrorBoundary.test.tsx` (fallback; Sentry not called without a DSN, called with one) |
