# 0017: Weather for daily logs: Open-Meteo commercial plan, geocoding by postal code or city

| Field | Value |
|---|---|
| Status | rejected |
| Date | 2026-12-12 |
| Author | cto-architect |
| Related tickets | S4-013 (weather auto-fill), S4-016 (stubbed weather in e2e) |

> **Decision (2026-12-12): rejected by the human.** Weather is entered manually in the daily log; there is no weather provider, no geocoding and no API key. S4-013 became "Daily log weather: manual entry". The rest of this record is kept as history.

## Context
`tech-stack.md` §3 names **Open-Meteo** for daily-log weather ("free, no key" in the S4-013 ticket). Checked on 2026-12-12 against Open-Meteo's terms and pricing pages:
- The free API is for **non-commercial use only** (limits: under 10,000 calls a day, 5,000 an hour, 600 a minute). A SaaS product sold to builders is commercial use.
- Commercial use needs a paid plan (Standard, Professional, Enterprise; fixed monthly price shown only in their subscription flow). Paid plans use an `apikey` parameter and `customer-` prefixed hosts (for example `customer-api.open-meteo.com`, `customer-geocoding-api.open-meteo.com`).
- The **Standard** plan includes the Forecast and Geocoding APIs but **not** the Historical APIs. The Forecast API serves the **past 92 days**, which matches S4-013 AC5 ("dates within the last 90 days").
- Data is licensed **CC BY 4.0**: attribution ("Weather data by Open-Meteo.com") must be shown.
- Project addresses have no coordinates (S1-008). The Geocoding API accepts a place name or a postal code (`name`, `countryCode`, `count`).

No new library is needed: calls go through `httpx` (already in the stack) from a queued job.

## Options considered
1. **Open-Meteo Standard plan in staging and production; stub locally and in tests.** Pros: one provider for geocoding and weather; past 92 days covered; no personal data sent (only coordinates and a date); predictable monthly cost. Cons: a recurring subscription and an account to manage (credentials in Vercel environment variables).
2. **Open-Meteo free tier.** Cons: violates the terms for commercial use. Rejected.
3. **US National Weather Service API** (free, public domain, US only). Pros: no fee. Cons: observations come from stations and only for recent days; past-date daily values (up to 90 days back) and precipitation totals are awkward to obtain; no geocoding (we would still need a geocoder).
4. **Manual weather only** (defer S4-013). Pros: no cost. Cons: loses the "reliable record of rain days" the field user story wants.

## Decision
Use **option 1**: the Open-Meteo **Standard** plan, called only from the `daily_logs.fetch_weather` job:
- Geocoding: `GET {geocoding_base}/v1/search?name=<postal code or "City, ST">&count=1&countryCode=US&language=en&format=json` (postal code preferred when present). The result (latitude, longitude, time zone, label) is cached per project and refreshed when the address changes.
- Weather: `GET {forecast_base}/v1/forecast?latitude=…&longitude=…&hourly=temperature_2m,precipitation,wind_speed_10m,weather_code&start_date=D&end_date=D&timezone=auto` (metric units; we convert, S4-013 AC10).
- Settings: `WEATHER_PROVIDER` (`stub` default in `local` and tests; `open_meteo` in staging and production), `OPEN_METEO_API_KEY` (secret; when set, the `customer-` hosts and `apikey` are used), `WEATHER_HTTP_TIMEOUT_SECONDS=5`. `.env.example` documents them.
- The weather block shows "Weather data by Open-Meteo.com" (CC BY 4.0 attribution).

**If rejected:** S4-013 ships with the provider switch set to `stub` everywhere except an explicit opt-in, so production shows manual weather only ("Add weather manually"), and the PM moves auto-fill to Phase 2 once a provider is funded. S4-016 AC7 still passes (it uses the stub).

## Consequences
- **Human action:** subscribe to Open-Meteo Standard for the production organization account, add `OPEN_METEO_API_KEY` to Vercel (Preview and Production) and to the S0-001 accounts checklist. Usage estimate: about two calls per daily log (one geocode per project, then one forecast per log), well under the plan's monthly quota for the beta.
- `tech-stack.md` §3 Weather row, once accepted: "Weather | **Open-Meteo** (paid Standard plan: Forecast API for the last 92 days and Geocoding API, via `httpx`; stub provider locally) | Daily-log auto-fill; attribution shown (CC BY 4.0) (DR-0017)".
- Only coordinates and a date leave our system (S4-013 AC7); the postal code or city is sent to the geocoder once per project address.
