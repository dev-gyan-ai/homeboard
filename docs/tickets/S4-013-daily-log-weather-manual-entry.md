# S4-013: Daily log weather: manual entry

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S4 / Phase 1 MVP build ("Plan and build") |
| MVP module | M8 Daily logs |
| Size | S |
| Dependencies | S4-012 (core) |
| Branch | `ticket/S4-013-daily-log-weather-manual-entry` |

---

## User story
As a **superintendent**, I want **to record the day's weather on my log in a few taps**, so that **the job has a reliable record of rain days and conditions**.

## Context
M8 lists weather on each daily log. **Scope change decided by the human on 2026-12-12:** DR-0017 (paid Open-Meteo) was rejected, so weather is **entered by hand** and no weather service, geocoding or API key is used anywhere. The original "weather auto-fill" ticket is repurposed (same ID). S4-012 creates the log and its weather columns; this ticket delivers the structured weather fields (validation, form, display in the log list and detail) and the weather text in the audience reads used by the portals. Units are US (°F). Weather is optional: a log saves without it.

## Acceptance criteria
- [ ] AC1: Given the daily log form (new or edit), then a "Weather" section offers **conditions** (a picklist: Clear, Partly cloudy, Cloudy, Fog, Drizzle, Rain, Heavy rain, Snow, Sleet or ice, Thunderstorm, Windy), **high** and **low** temperature in whole °F, **precipitation** (Yes / No / not set) and a short **weather note** (up to 200 characters). Every field is optional and the log saves with none of them.
- [ ] AC2: Validation: temperatures outside -80 to 140 °F, a low above the high, a condition not in the list, a precipitation value other than yes/no/empty and a note over 200 characters are rejected with field-level errors; nothing is saved.
- [ ] AC3: Display: the log detail shows one line such as "Rain, 54/41 °F, precipitation, Muddy site, no pour" built only from the fields that are set; the log list card shows the condition and temperatures; a log with no weather shows "No weather recorded" in the detail and nothing on the card.
- [ ] AC4: Editing: whoever may edit the log (S4-012 rules) can change or clear each weather field; clearing all of them removes the weather line.
- [ ] AC5: Audience reads: the S4-012 audience functions return a `weather_summary` string built by the same rule as AC3 (or empty when no weather is set) and never return weather of an unshared log; a test proves both.
- [ ] AC6: No outside calls: no weather API, geocoding, background job, setting or API key exists for weather; a test asserts no weather-related settings exist and saving a log makes no outgoing HTTP request.
- [ ] AC7: Mobile: at 375 px the weather section fits without horizontal scroll, the picklist and Yes/No controls have 44 px targets, temperatures open a numeric keypad, and the section sits above the sticky Save button without covering it.
- [ ] AC8: Tenancy and permissions are those of S4-012 (weather is part of the log record); Office and other organizations cannot change weather (covered by a test on the log update route with weather fields).

## Out of scope
- Automatic weather of any kind (DR-0017 rejected), forecasts, alerts, hourly data, a metric toggle, wind and precipitation amounts, weather on the schedule, automatic delays.

## Dependencies
- **Depends on:** S4-012 core (log record, weather columns, form and detail slots).
- **Blocks:** S4-016 (asserts manual weather on a phone-posted log).
- **Can be built in parallel with:** S4-007 to S4-011, S4-012 media, S4-014, S4-015.

---

## Technical approach
*(cto-architect)*

**Owns:** backend `daily_logs/weather/schemas.py` and `daily_logs/weather/service.py` (stubs created by S4-001 with the final names, see below), `backend/tests/daily_logs/weather/**`; frontend `features/daily-logs/weather/WeatherFields.tsx` and `WeatherSummary.tsx` (stubs created by S4-012). No migration, no router, no job, no settings, and no tenancy section of its own (weather rides on S4-012's `daily_log` resource; S4-001 no longer creates `daily_logs_weather.py`).

**Data / migrations:** none. S4-012 creates the columns on `daily_logs`: `weather_condition varchar(20) NULL` (CHECK in the list below), `weather_high_f smallint NULL`, `weather_low_f smallint NULL` (CHECK −80..140 each and `low <= high` when both set), `weather_precipitation boolean NULL`, `weather_note varchar(200) NULL`.

**Backend (module, services, endpoints, permissions, jobs):**
```python
# daily_logs/weather/schemas.py
class WeatherCondition(StrEnum): CLEAR="clear"; PARTLY_CLOUDY="partly_cloudy"; CLOUDY="cloudy"; FOG="fog"; DRIZZLE="drizzle"
    RAIN="rain"; HEAVY_RAIN="heavy_rain"; SNOW="snow"; SLEET_ICE="sleet_ice"; THUNDERSTORM="thunderstorm"; WINDY="windy"
CONDITION_LABELS: Mapping[WeatherCondition, str]     # "Partly cloudy", "Sleet or ice", ...
class WeatherIn(BaseModel):                           # extra="forbid"; every field optional
    condition: WeatherCondition | None = None
    high_f: int | None = Field(None, ge=-80, le=140, strict=True)
    low_f: int | None = Field(None, ge=-80, le=140, strict=True)
    precipitation: bool | None = None
    note: str | None = Field(None, max_length=200)   # trimmed; "" -> None
    # model validator: low_f > high_f -> error on "low_f" ("Low can't be above high")
class WeatherOut(BaseModel): condition; condition_label; high_f; low_f; precipitation; note; summary: str | None

# daily_logs/weather/service.py (pure, no DB)
def weather_columns(data: WeatherIn | None) -> dict[str, object]    # maps to the five columns (None -> all NULL)
def weather_out(log_row) -> WeatherOut | None                       # None when every column is NULL
def format_weather_summary(*, condition, high_f, low_f, precipitation, note) -> str | None
    # parts joined with ", ": label; "54/41 °F" (both) | "High 54 °F" | "Low 41 °F"; "precipitation" | "no precipitation"; note
```
- S4-012's `LogCreate`/`LogUpdate` carry `weather: WeatherIn | None` (on update, a sent `weather` object replaces all five fields; `null` clears them; absent leaves them). S4-012's service calls `weather_columns`, its `LogOut.weather` uses `weather_out`, its list card uses `condition_label`/temperatures, and its audience reads set `weather_summary = format_weather_summary(...)`. Field errors arrive as `body.weather.high_f` etc. through the standard 422 envelope (AC2).
- S4-001's stubs: `schemas.py` defines `WeatherIn` with `extra="forbid"` and no fields, `WeatherOut`, `WeatherCondition` empty, and `service.py` functions returning empty results, so S4-012 builds and merges first; this ticket fills them in without touching S4-012's files.

**Frontend (routes, screens, components, API calls):**
- `WeatherFields.tsx` (`{value: WeatherIn | null; onChange; errors}`), rendered by S4-012's form: conditions as a native `<select>` (44 px) with the labels from the generated enum plus "Not set"; high/low `<input type="number" inputMode="numeric" min=-80 max=140>`; precipitation as a three-state segmented control (Yes, No, Not set; 44 px); note `<input maxLength=200>` with counter; inline errors from the API; stacks in one column below 768 px (AC1, AC7).
- `WeatherSummary.tsx` (`{weather: WeatherOut | null; variant: "detail" | "card"}`): detail shows `summary` or "No weather recorded"; card shows label and "54/41 °F" or nothing (AC3).

**Security and tenancy:** unchanged from S4-012: weather is stored on the log row, written only through S4-012's create/update routes (permission and tenancy checks there) and exposed to audiences only through the shared-log audience reads. No outgoing network calls, secrets or settings (AC6).

**Tests to write (mapped to ACs):**
| AC | Tests |
|---|---|
| AC1 | `test_weather_schema.py::test_all_optional_and_each_field_saved` (API create via S4-012 route); FE `WeatherFields.test.tsx` (all controls, labels, "Not set") |
| AC2 | parametrized 422s with field paths: −81, 141, 1.5, "hot", low > high, precipitation "maybe", 201-char note; DB CHECK test (direct insert with low > high fails) |
| AC3 | `test_weather_summary.py` table (each combination incl. only note, only low, none → None); FE `WeatherSummary.test.tsx` detail and card |
| AC4 | `::test_update_replaces_and_null_clears`, `::test_absent_weather_unchanged` |
| AC5 | `tests/daily_logs/test_logs_audience.py::test_weather_summary_present_for_shared_absent_for_unshared` |
| AC6 | `::test_no_weather_settings` (Settings fields contain no `weather`/`open_meteo` names); `::test_save_log_makes_no_http_request` (`httpx` transport patched to fail on any request) |
| AC7 | FE 375 px layout, 44 px targets, numeric `inputMode`; manual phone check recorded |
| AC8 | `::test_office_update_weather_403`, `::test_other_org_log_weather_404` |

**Risks / open questions:**
1. Weather is only as complete as what the field user records; a later phase can add a provider with a new decision record (DR-0017 stays as history).

**Work split and order:** 1) backend-dev: schemas, pure service, tests (after S4-012 core merges). 2) frontend-dev: `make gen-api`; `WeatherFields`, `WeatherSummary`, tests. **Parallel with** S4-007 to S4-011, S4-012 media, S4-014, S4-015.

---

## Build notes
*(backend-dev / frontend-dev)*

## Test evidence
*(backend-dev / frontend-dev / orchestrator)*

---

## Review
*(code-reviewer)*
