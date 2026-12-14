# S2-015: Why pages load slowly on localhost (findings)

Measured 2026-12-13 on the human's machine (Windows 11, Docker Desktop, repo on the Windows
drive, so the dev containers poll their bind mounts: `WATCH_POLLING=true`). Throwaway stack
`hb-s2015` with the seed data plus 120 leads, 40 in-progress projects, 40 estimates (one with
300 lines) and the Home builder starter pack (61 cost codes, 75 items). Two other HomeBoard
stacks were running on the same Docker VM, as they usually are during a sprint.

**Summary:** the API is not the problem: every page's endpoints answer in 25–100 ms with a
small, fixed number of SQL queries (no N+1). The time went to the **Vite dev server**: polling
about 530 files every 100 ms filled Node's 4-thread libuv pool, so serving modules and the
`/api` proxy's DNS lookups waited in a queue. A page's first visit took **12–24 s** and the Home
page's five parallel API calls finished one after another (0.6 → 3.2 s). Three dev-config
changes bring the first visits to about **1 s**.

## Page timings in the browser (full page load: modules + API data)

| Page | Before | After | What was slow | Cause | Fix |
|---|---|---|---|---|---|
| Home dashboard | 6.3 s (6.9 s on a repeat load; 14–20 s right after a dev-server start) | 1.2 s | Dashboard calls finished at 0.6, 1.2, 1.8, 2.4, 2.9 s; modules up to 20 s cold | Proxy DNS lookups and module reads queued behind polling `fs.stat` calls on libuv's pool | DNS cache for the proxy; polling interval 1 s |
| Leads board | 15.1 s | 1.1 s | Module compile on first visit | As above, plus on-demand compile | `server.warmup` + polling interval |
| Projects | 15.7 s | 0.9 s | Same | Same | Same |
| Estimates list | 15.3 s | 1.0 s | Same | Same | Same |
| Estimate editor (300 lines) | 24.1 s | 3.1 s (data at 1.1 s) | Modules, then about 1.5 s of main-thread rendering of 300 rows | Module compile; React renders every row | Warmup + interval fixed the 21 s; row rendering is a proposed follow-up |
| Catalog items | 12.4 s | 1.1 s | `ItemsPage.tsx` alone took 2.0 s to compile, then its imports 1.5 s | Same | Same |

Timings come from separate runs, so the same measurement can differ by a few tenths of a second between tables and the code comment (for example the last Home call at 2.9 s or 3.2 s). "Before" is the `main` config after a dev-server restart, visiting each page once in turn;
"after" is the same sequence with this ticket's `vite.config.ts`. With warmup, a page opened
in the first ~30 s after the dev server starts competes with the background compile (Home took
7.9 s once in that window); after that every page measured about 1 s.

## Proxy check: five parallel calls through Vite (Home page's dashboard calls)

| Setup | Completion times (s) |
|---|---|
| Direct to the API (port 8300) | 0.04–0.10 |
| Through Vite, `main` config | 0.64, 1.25, 2.02, 2.64, 3.20 |
| Through Vite, polling off (diagnosis only) | 0.04–0.10 |
| Through Vite, `UV_THREADPOOL_SIZE=16` (rejected: web container CPU 25% → 75%) | 0.19–0.86 |
| Through Vite, DNS cache (this ticket) | 0.04–0.13 (one 0.7–1.1 s lookup after the dev server starts) |

## API endpoints (in-process, no proxy; median of 5; SQL counted with an engine listener)

| Page | Endpoint | Time | Queries | SQL time |
|---|---|---|---|---|
| Shell | `GET /auth/me` | 24 ms | 4 | 8 ms |
| Shell | `GET /organizations/current` | 40 ms | 3 | 24 ms |
| Home | `GET /dashboard/leads-summary` | 52 ms | 10 | 28 ms |
| Home | `GET /dashboard/follow-ups` | 62 ms | 9 | 37 ms |
| Home | `GET /dashboard/active-jobs` | 67 ms | 7 | 43 ms |
| Home | `GET /dashboard/getting-started` | 53 ms | 3 | 43 ms |
| Leads board | `GET /leads` | 76 ms | 6 | 42 ms |
| Projects | `GET /projects` | 86 ms | 7 | 51 ms |
| Estimates list | `GET /estimates` | 62 ms | 5 | 37 ms |
| Estimate editor | `GET /estimates/{id}` | 48 ms | 6 | 27 ms |
| Estimate editor | `GET /estimates/{id}/sheet` (300 lines) | 99 ms | 9 | 53 ms |
| Estimate editor | `GET /estimates/{id}/versions` | 60 ms | 6 | 40 ms |
| Estimate editor | `GET /estimates/{id}/catalog-sources` | 59 ms | 4 | 28 ms |
| Catalog | `GET /catalog/items` | 57 ms | 5 | 32 ms |
| Catalog | `GET /catalog/cost-codes` | 52 ms | 3 | 31 ms |
| Estimates | `GET /estimate-templates` | 39 ms | 3 | 23 ms |

Query counts don't grow with the number of rows (120 leads, 300 lines), so there is no N+1.
The known suspects are real but small: the leads summary runs 10 queries in 52 ms, and the
300-line sheet takes about 0.1 s here (its 0.5 s test budget is hit only on a loaded CI runner).
Each request opens one new Postgres connection (`NullPool`, by design for serverless), which is
part of the 15–40 ms gap between total and SQL time. No index or query change is justified by
these numbers, so this ticket changes no backend code.

## Other checks

| Check | Measured | Finding |
|---|---|---|
| Vite idle CPU with polling | about 25% of a core per dev server (main config); 0.1% with polling off | Each running stack's web container costs a quarter core even when idle |
| Vite cold start | "ready" in about 1 s | The server starts fast; the cost is compiling modules on the first visit |
| Vite dependency re-optimisation | none seen in the logs | Not a cause |
| api container restart to first healthy response | 11.0–11.3 s | `import app.main` takes about 7–8 s (`python -X importtime`), spread over many modules' Pydantic schemas and routers, read from the bind mount; the same happens on every `--reload` after a backend file changes |
| Repeat `GET /auth/me` | Called twice on every full page load (shell, then route) and before `/organizations/current`, which is before the page's own calls | A serial chain of about 3 calls (about 0.3 s) before the page's data starts |

## Fixes in this ticket (all in `frontend/vite.config.ts`, dev server only)

1. **DNS cache for the `/api` proxy agent:** answers are kept 10 s, refreshed in the background,
   and shared by concurrent lookups, so a new proxy socket no longer waits on libuv's pool.
   Before/after: Home page's parallel calls 0.6–3.2 s → 0.04–0.13 s.
2. **Polling interval 1 s** (`binaryInterval` 2 s) instead of chokidar's 100 ms default. Cold Home
   load 20 s → 0.9 s (with fix 1). HMR now picks up a saved file within about a second.
3. **`server.warmup`** of `src/main.tsx`, `src/routes/**` and `src/features/**` (not tests): the
   dev server compiles modules in the background after it starts, so a page's first visit no
   longer waits for them. First visits 12–24 s → 0.9–3.1 s (with fixes 1 and 2).

Production is unaffected: the built app has no dev server, proxy or file watcher.

## Proposed follow-ups (not done here)

| Proposal | Why | Size |
|---|---|---|
| Move the working copy into the WSL2 filesystem (or a Docker volume) so the containers get file events and polling can be off | Removes the root cause; with polling off a cold Home load took 1.1 s and the dev server used 0.1% CPU | S (docs and a setup step; the human's call, it changes where the repo lives) |
| Render the estimate sheet's rows more cheaply (memoised rows or windowing) | About 1.5 s of main-thread rendering for 300 lines after the data arrives | M |
| Reduce `app.main` import time (lazy imports of rarely used modules, fewer import-time Pydantic models) | 7–8 s import on every api start and every `--reload`; also matters for Vercel cold starts | M |
| Remove the duplicate `/auth/me` and start page queries in parallel with `/organizations/current` | About 0.3 s serial chain on every full page load | S |
| Let the dashboard ask the follow-ups service for overdue and due-today items only, with a limit | The card loads the next 7 days of follow-ups and keeps 5; cheap at today's volumes, grows with them | S |
