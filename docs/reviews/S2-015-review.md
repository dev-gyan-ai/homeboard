# Review: S2-015, round 1 (light review)

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S2-015-loading-and-perf`, uncommitted working tree on top of `68f9e6c` (= `origin/main`) |
| Reviewed | 2026-12-13 |
| Checks run | `docker compose run --rm --no-deps web npx vitest run src/components/GlobalLoadingBar.test.tsx` → 7 passed. Read Vite 7.3.8 / Vitest sources in the container to confirm `server.warmup` only runs on `listen()` (Vitest creates its server in middleware mode without listen, so no warmup under Vitest). Full suites, lint and typecheck not run (per brief). |

Scope: `GlobalLoadingBar.tsx` + test, `routes/__root.tsx`, `styles/globals.css`, `vite.config.ts` (dev-server only), `docs/reviews/S2-015-performance-findings.md`. No backend, API, auth, tenancy or money code touched; `package.json` / lockfile unchanged (no new dependency, AC6).

## Blocking findings
None.

## Advisory findings
| # | File:line | Suggestion |
|---|---|---|
| A1 | `docs/tickets/S2-015-loading-indicator-and-perf.md` (Build notes) | Build notes say `vite.config.ts` had "only lint fixes ... logic unchanged", but the diff adds the DNS cache, warmup and polling interval (+83 lines). Reword so the ticket records what actually changed (the Technical approach already does). |
| A2 | `frontend/vite.config.ts:55-60` | `cachedLookup` with `options.all` and no address of the wanted family calls back `(null, [])`; `dns.lookup` would return an `ENOTFOUND` error instead. Also a string `family` (`"IPv4"`/`"IPv6"`, allowed by `LookupOptions`) is treated as "any". Neither occurs with Node 22's `net` + a Docker service name (numeric family, `all: true`, always ≥1 IPv4 address), so dev impact is nil; for contract fidelity, error on an empty list in both branches and map the string families. |
| A3 | `frontend/vite.config.ts:51-53, 36-41` | A changed API container IP is picked up, but late: new sockets use the cached IP for up to 30 s, and the first lookup after the TTL still answers with the stale IP (stale-while-revalidate), so after `docker compose up --force-recreate api` with a new IP, proxied calls can fail (502 / connect timeout) for up to ~30 s. Acceptable for a dev server; consider a shorter TTL (e.g. 5 s, still a cache hit for a page's burst) or a note in the comment. Minor race too: the failure handler writes `dnsCache.set(hostname, ...)` / `delete` unconditionally, which could overwrite a newer entry; guard with `if (dnsCache.get(hostname) === entry)`. Failures are never cached (verified). |
| A4 | `docs/reviews/S2-015-performance-findings.md` | Numbers for the same measurement differ across places: Home parallel calls are "0.6, 1.2, 1.8, 2.4, 2.9 s" (page table), "0.64 ... 3.20" (proxy table) and "0.6, 1.2, 1.9, 2.6 and 3.2 s" (`vite.config.ts` comment); cold Home after is "0.9 s" (fix 2) vs "1.2 s" (page table). Coherent as separate runs, but say so (or use one run) so the before/after evidence for AC8 is unambiguous. |
| A5 | `frontend/src/components/GlobalLoadingBar.tsx:13-15` | `useIsFetching()` counts background refetches, so the files/photos 5 s thumbnail polling (and window-focus refetches) will flash the bar whenever a refetch takes >200 ms (noted in Build notes). If that proves noisy, count only queries without data (`useIsFetching({ predicate: q => q.state.data === undefined })`) or exclude via `meta`. |
| A6 | `frontend/src/components/GlobalLoadingBar.test.tsx:150-158` | AC5 is asserted by class names only (jsdom cannot evaluate `prefers-reduced-motion`); acceptable, but a Playwright check with `reducedMotion: "reduce"` in a later e2e ticket would verify the computed `animation-name: none`. |

## Acceptance-criteria coverage
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 | yes | "does not show when busy for less than the delay (AC1)" (query path; route/mutation share the same `busy` flag) |
| AC2 | yes | query, mutation and route-pending tests with fake timers |
| AC3 | yes | same tests assert removal after settle |
| AC4 | yes | role + accessible name + `aria-live="polite"` sr-only text |
| AC5 | yes (class-level) | see A6; `motion-reduce:animate-none` + static full-width bar |
| AC6 | yes | Tailwind classes + `@theme` keyframes (Tailwind ^4.3.5), no dependency change; Vitest + fake timers |
| AC7 | doc | findings doc has the per-page table, per-endpoint SQL counts, Vite first-load, polling effect and api cold start |
| AC8 | doc | each of the 3 dev-config fixes has before/after timings; larger items listed as follow-ups (see A4) |
| AC9 | by inspection | no backend, OpenAPI or migration change; full suites/lint/typecheck to be confirmed by the orchestrator's VERIFY step |

## Notes verified
- DNS lookup: concurrent lookups share one in-flight promise; cache hit skips libuv's pool; rejection is handled on `entry.answer` (no unhandled rejection) and never cached (falls back to the previous answer with `at: 0`, or deletes the host); callbacks are always async; `options.all` and numeric `family` handled.
- `http.Agent` forwards `lookup` to `net.createConnection`, so the cache is used by the proxy. Proxy/agent/watch/warmup only affect `vite dev` (and `vite preview`, which inherits `server.proxy`); `vite build` output is unaffected. Vitest: middleware-mode server without `listen()`, so no warmup; the module-level `Map` is inert.
- Loading bar: delay timer reset on any idle gap; hidden immediately when idle (`busy && shown`); `pointer-events-none`, `fixed`, 3 px, no layout shift; mounted once in the root route.
