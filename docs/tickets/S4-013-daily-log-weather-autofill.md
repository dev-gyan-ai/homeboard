# S4-013: Daily log weather auto-fill (background job, fails gracefully)

| Field | Value |
|---|---|
| Status | designed |
| Sprint / Phase | S4 / Phase 1 MVP build ("Plan and build") |
| MVP module | M8 Daily logs |
| Size | M |
| Dependencies | S4-012 |
| Branch | `ticket/S4-013-daily-log-weather-autofill` |

---

## User story
As a **superintendent**, I want **the day's weather filled in on my log automatically**, so that **I don't type it and the record of rain days is reliable**.

## Context
M8: "weather (auto-filled from a weather API by project location)"; the tech stack names **Open-Meteo** (free, no key). Calls to an outside service never happen inside a user's request: a queued background job fetches the weather and writes it onto the log. Weather must **never** block or break posting a log. Project addresses have city, state and postal code but no coordinates (S1-008 left geocoding out), so the job turns that into a location through Open-Meteo's place lookup and remembers the result. Units are US (°F, mph, inches).

## Acceptance criteria
- [ ] AC1: Given a new log for a project with a city, state or postal code, when the log is saved, then a background job is queued and on success the log's weather (conditions, high and low, precipitation, wind) is filled for the **log's date** and shows "Weather: Light rain, 54/41 °F, 0.12 in, wind 9 mph" with a small "Auto" label.
- [ ] AC2: The job never overwrites values the author typed; empty fields are filled; a field the author changes later is marked manual and never overwritten by a refresh.
- [ ] AC3: Given the weather service down, slow (over 5 seconds), erroring, or a location that cannot be found, the log is saved normally, the weather area says "Weather unavailable. Add it manually or try again", the job retries a few times with delay then stops, and no error shows at save time.
- [ ] AC4: A "Refresh weather" action (for users who can edit the log) queues the job again; the project's found location is remembered per project (no repeat lookup for later logs) and looked up again when the address changes. A project with no address data queues no job and says "Add a project address to get automatic weather".
- [ ] AC5: Dates: weather is for the log's organization-local calendar date (S1-001) at the project's location, not the device or UTC date. Today uses values so far; dates within the last 90 days use that date's values; older logs are not auto-filled and say so. A test proves a log posted at 23:30 organization time requests that day even when UTC is already the next day.
- [ ] AC6: Idempotency: a duplicate job does not overwrite newer manual edits or duplicate anything; a log removed before the job runs ends quietly.
- [ ] AC7: Privacy: only the location and date are sent to the weather service (a unit test with a stub inspects the outgoing request); no organization, client or personal data.
- [ ] AC8: Tenancy and permissions: the job reads and writes only the organization in its payload (a payload with another organization's log id does nothing); refresh needs permission to edit the log; the stored location is covered by the tenant-isolation registry (log weather section).
- [ ] AC9: Local development and automated tests never call the real service: a stub is used in local Docker and tests, switchable by configuration, and one documented manual check against the real service is recorded in the test evidence.
- [ ] AC10: Units: metric values are converted and rounded in a unit-tested function (temperatures whole °F, precipitation two decimals in inches, wind whole mph; for example 0.3 mm becomes 0.01 in).
- [ ] AC11: Mobile: at 375 px the weather block reads on two lines, Refresh has a 44 px target, and manual weather fields keep working when auto-fill fails.

## Out of scope
- Forecasts for future days, alerts, radar, hourly data, metric toggle, weather on the schedule or automatic delays.
- Street-level geocoding and a map pin on the project.

## Dependencies
- **Depends on:** S4-012 (log and weather fields, job registry from S4-001), Sprint 0 queue (`enqueue()`), S1-008 (project address).
- **Blocks:** S4-016 (tolerates success or graceful failure).
- **Can be built in parallel with:** S4-007, S4-008, S4-009, S4-010, S4-011, S4-014, S4-015.

---

## Technical approach
*(cto-architect)*

Provider per **DR-0017** (Open-Meteo paid Standard plan in staging and production, stub locally and in tests; the free tier is non-commercial only, so the ticket's "free, no key" no longer holds). **Owns:** `daily_logs/weather/**` (fills the S4-001 stubs and S4-012's `hooks.py`), `daily_logs/jobs.py`, `core/config.py` (three settings) and `.env.example`, `tests/tenancy/sections/daily_logs_weather.py`; frontend `features/daily-logs/weather/**` (fills `WeatherStatus.tsx`). Uses S4-012's `system_get_log_for_weather` / `system_set_weather` and S4-001's `projects.service.system_get_project_brief` (has street, city, state, postal code).

**Data / migrations:** one add-only migration `…_project_weather_locations` (the log's weather columns already exist from S4-012).
| Table | Columns | Indexes / constraints |
|---|---|---|
| `project_weather_locations` | `id`, `organization_id UUID NOT NULL`, `project_id UUID NOT NULL FK projects`, `address_hash char(64) NOT NULL` (sha256 of normalized `postal_code|city|state`), `status varchar(10) NOT NULL` (`found`, `not_found`), `latitude NUMERIC(8,5) NULL`, `longitude NUMERIC(8,5) NULL`, `timezone varchar(64) NULL`, `label varchar(120) NULL` ("Austin, TX"), `looked_up_at timestamptz NOT NULL` | unique `(organization_id, project_id)`; CHECK found ⇒ lat/lon not null |
No street address is stored or sent. `not_found` is cached so a bad address is not re-queried until it changes (AC4).

**Backend (module, services, endpoints, permissions, jobs):**

*Settings (`core/config.py`, `.env.example`, AC9):* `WEATHER_PROVIDER: Literal["stub", "open_meteo", "off"] = "stub"` (`stub` is refused when `APP_ENV` is staging or production), `OPEN_METEO_API_KEY: SecretStr | None`, `WEATHER_HTTP_TIMEOUT_SECONDS: float = 5`. With a key, hosts are `customer-geocoding-api.open-meteo.com` and `customer-api.open-meteo.com` plus `apikey`; without a key in `open_meteo` mode the app refuses to start outside `local` (no accidental commercial use of the free tier).

*Pure helpers:*
- `weather/units.py` (AC10): `c_to_f(Decimal) -> int`, `mm_to_in(Decimal) -> Decimal` (2 places), `kmh_to_mph(Decimal) -> int`; all `ROUND_HALF_UP`, inputs parsed from the JSON as `Decimal(str(x))` (never float arithmetic). 0.3 mm → 0.01 in; 0.1 mm → 0.00 in.
- `weather/codes.py`: WMO weather code → label ("Clear", "Partly cloudy", "Fog", "Light rain", "Rain", "Heavy rain", "Snow", "Thunderstorm", …) and a severity rank; the day's condition is the most severe code among the hours used.
- `weather/aggregate.py`: `summarize(hours: HourlySeries, *, day: date, until_hour: int | None) -> WeatherResult` = high max temp, low min temp, precip sum, wind max, conditions most severe; `until_hour` (location-local) for today (values so far, AC5); fewer than 1 usable hour → `ProviderError("no_data")`.

*Provider (`weather/provider.py`, AC7):*
```python
class WeatherProvider(Protocol):
    async def geocode(self, q: LocationQuery) -> GeoResult | None          # None = not found; raises ProviderError
    async def hourly(self, lat: Decimal, lon: Decimal, day: date) -> HourlySeries   # raises ProviderError
def get_provider() -> WeatherProvider          # by settings; tests override with a fake
```
`LocationQuery{postal_code, city, state}` only (no street, no names). `OpenMeteoProvider` uses one `httpx.AsyncClient(timeout=WEATHER_HTTP_TIMEOUT_SECONDS)` per job run, a generic `User-Agent`, no cookies; geocode `GET /v1/search?name=<postal code, else "City, ST">&count=1&countryCode=US&language=en&format=json` (US only in the MVP; with only a city, results are filtered to the matching `admin1` state); forecast `GET /v1/forecast?latitude&longitude&hourly=temperature_2m,precipitation,wind_speed_10m,weather_code&start_date=D&end_date=D&timezone=auto`. Timeout, connection error, 5xx and 429 → `ProviderError(retryable=True)`; 4xx other → `ProviderError(retryable=False)`. `StubProvider` (default locally and in tests, deterministic): any query returns a fixed location unless city is "Nowhere" or postal code "00000" (not found) or city "Failtown" (`ProviderError(retryable=False)`, so the local e2e failure case ends at once; the retry path is covered by unit tests with a fake provider); every date returns the same fixed metric hourly series that converts to "Light rain, 54/41 °F, 0.12 in, wind 9 mph" (S4-016 asserts this string).

*Hook (`weather/hooks.py`, called by S4-012 after commit):*
```python
async def after_log_saved(db, ctx, *, log_id: UUID, project_id: UUID, log_date: date) -> None
async def request_weather(db, ctx, log_id: UUID) -> WeatherStateOut     # refresh endpoint; DAILY_LOGS_MANAGE and (author or PROJECTS_MANAGE)
```
Decision (shared by both): all five fields manual → nothing; project brief has no postal code and no city+state → `weather_status = 'no_address'`, no job (AC4); `log_date < org_today − 90 days` → `too_old`, no job (AC5); else set `pending`, new `weather_request_id = uuid7()`, `weather_requested_at = now()`, `weather_attempts = 0`, commit, then `enqueue("daily_logs.fetch_weather", {organization_id, log_id, request_id})` with retries 3 and backoff (QStash). Enqueue failure → `failed` (logged to Sentry); the log save itself already committed, so posting never breaks (AC3).

*Job (`daily_logs/jobs.py` → `weather/service.py::system_fetch_weather(db, payload)`, AC1–AC6, AC8):*
1. `system_get_log_for_weather(organization_id, log_id)`: not found, removed, or `weather_request_id != request_id` (superseded by a newer refresh) → return quietly (AC6).
2. Increment `weather_attempts` (own short transaction).
3. Location: `system_get_project_brief(organization_id, project_id)`; compute `address_hash`; cached row with the same hash → reuse; else geocode and upsert (`not_found` cached). Not found → set `failed` and return (no retry).
4. `hourly(lat, lon, log_date)`; `until_hour` = current hour in the location's time zone when `log_date` is today there, else `None`; `summarize`.
5. `system_set_weather(organization_id, log_id, request_id, result)`: one conditional `UPDATE daily_logs SET weather_x = CASE WHEN 'x' = ANY(weather_manual_fields) THEN weather_x ELSE :x END, …, weather_status = 'filled', weather_fetched_at = now() WHERE id = :id AND organization_id = :org AND weather_request_id = :rid AND deleted_at IS NULL` (manual edits made after the job started are respected atomically; a duplicate delivery rewrites identical values, AC2, AC6).
6. Retryable `ProviderError`: if `weather_attempts < 4` raise (QStash retries with delay); else set `failed` and return. Non-retryable → `failed`.
The organization is taken only from the payload and every query filters by it; a payload naming another organization's log finds nothing (AC8).

*Endpoint (`weather/router.py`, tag `daily_logs`, handler `weather_refresh`):* `POST /api/v1/daily-logs/{log_id}/weather/refresh` → 202 `WeatherStateOut{status, conditions, high_f, low_f, precip_in, wind_mph, manual_fields, fetched_at, attribution}`; `DAILY_LOGS_MANAGE` + service rule (author or `PROJECTS_MANAGE`); 422 `no_project_address` / `log_too_old` with the AC messages. S4-012's `LogOut.weather` carries the same fields; `attribution = "Weather data by Open-Meteo.com"` when `filled` by the real provider, `null` otherwise.

**Frontend (routes, screens, components, API calls):**
- `weather/WeatherStatus.tsx` (`{log: LogOut; canEdit: boolean}`), used in the S4-012 form and detail: `filled` → "Weather: Light rain, 54/41 °F, 0.12 in, wind 9 mph" with an "Auto" badge on auto fields' line (manual-only values show no badge) and the attribution in small text; `pending` (or `none` right after save) → "Getting weather…"; `pending` with `weather_requested_at` older than 10 minutes, or `failed` → "Weather unavailable. Add it manually or try again"; `no_address` → "Add a project address to get automatic weather" (link to the project's edit dialog for `projects.manage`); `too_old` → "Weather isn't filled in automatically for logs older than 90 days". "Refresh weather" button (44 px, `canEdit`, not for `no_address`/`too_old`) calls the refresh route and invalidates the log. While any visible log is `pending`, the log query refetches every 5 s for up to 2 minutes (`refetchInterval`). Two lines at 375 px; manual fields stay editable in every state (AC11).

**Security and tenancy:**
- Only `LocationQuery` (postal code or city and state) and coordinates plus a date leave the system; no organization, project name, street, user or client data; `httpx` sends no auth other than the API key (AC7).
- The job is a `system_` path filtered by the payload organization; refresh is a builder route scoped through S4-012's log loader (foreign → 404).
- The API key is a secret in Vercel env vars only (CLAUDE.md rule 9).

**Tests to write (mapped to ACs):** `backend/tests/daily_logs/weather/`, jobs inline, provider faked.
| AC | Tests |
|---|---|
| AC1 | `test_weather_job.py::test_create_queues_job_and_fills` (stub → exact display string); FE `WeatherStatus.test.tsx` text and Auto badge |
| AC2 | `::test_manual_fields_never_overwritten`, `::test_empty_fields_filled`, `::test_manual_edit_between_start_and_write_respected`; S4-012 update rule (unchanged resend marks nothing manual) |
| AC3 | provider fake raising timeout/5xx/429 → retried (job raises) up to 4 attempts then `failed`; not found → `failed` without retry; `::test_log_save_unaffected_when_enqueue_fails`; `httpx.MockTransport` delaying > 5 s → timeout error class |
| AC4 | `::test_refresh_requeues_new_request_id`, `::test_location_cached_no_second_geocode`, `::test_address_change_regeocodes`, `::test_no_address_no_job_status` |
| AC5 | `::test_2330_org_time_requests_org_date` (time frozen 05:30 UTC, org `America/Chicago`; outgoing `start_date` = previous UTC day), `::test_today_uses_hours_so_far`, `::test_older_than_90_days_too_old_no_job` |
| AC6 | `::test_duplicate_job_no_change`, `::test_superseded_request_id_ignored`, `::test_removed_log_ends_quietly` |
| AC7 | `test_open_meteo_provider.py` with `httpx.MockTransport`: geocode and forecast requests carry only the allowed query keys (asserted exhaustively) and no other identifying headers; customer hosts and `apikey` when a key is set |
| AC8 | `::test_payload_other_org_log_does_nothing`; refresh role matrix (author, PM OK; Field on other's log 403; Office 403; Client/Sub 403); `sections/daily_logs_weather.py`: `project_weather_locations` registered with `no_access_path_reason="written and read only by the weather job filtered by payload organization_id"` plus `ScopedRoute("POST /api/v1/daily-logs/{log_id}/weather/refresh", proof="tests/daily_logs/weather/test_weather_job.py::test_refresh_foreign_log_404")` |
| AC9 | `::test_default_provider_is_stub_in_tests`; `::test_open_meteo_without_key_refused_outside_local`; manual check against the real service (one log, staging) recorded in Test evidence |
| AC10 | `test_units.py` (table: 0 °C → 32, −40 → −40, 12.25 → 54, 0.3 mm → 0.01, 25.4 → 1.00, 14.5 km/h → 9, half-up boundaries), `test_codes.py`, `test_aggregate.py` |
| AC11 | FE 375 px two-line layout, 44 px Refresh, manual fields editable when `failed` |

**Risks / open questions:**
1. **Human decision (DR-0017):** paid Open-Meteo Standard plan and account. If rejected, production runs with `WEATHER_PROVIDER=off` (the hook queues nothing, status stays `none`, the block shows only manual fields) and auto-fill moves to a later phase. The stub is never used in staging or production (it returns fake values).
2. City-only lookup can pick the wrong place for common names; the postal code is preferred and the result label ("Springfield, IL") is shown in the weather block on hover/detail so the user can spot a wrong match.
3. QStash retry counts and delays are set at `enqueue()`; if Sprint 0's `enqueue()` does not expose retries, the job counts attempts itself (already designed) and the default QStash retry policy applies.

**Work split and order:** 1) backend-dev: settings, migration, units/codes/aggregate, providers, hook, job, refresh route, section, tests. 2) frontend-dev: `make gen-api`; `WeatherStatus`, refresh, polling, tests. After S4-012 core merges. **Parallel with** S4-007 to S4-011, S4-014, S4-015.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
