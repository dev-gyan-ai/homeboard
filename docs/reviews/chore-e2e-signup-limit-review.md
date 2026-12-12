# Review: chore-e2e-signup-limit, round 1

| Field | Value |
|---|---|
| Verdict | **APPROVE** |
| Branch / commit | `ticket/chore-e2e-signup-limit-x` @ `1263847` (based on `main` `6d5a30a`) |
| Reviewed | 2026-12-12 |
| Review type | Full (touches an auth rate limit) |
| Checks run | `docker compose run --rm api pytest tests/test_settings.py tests/auth -q` → **362 passed**. Also ran an ad-hoc probe of `load_settings()` inside the `api` container (script in the reviewer's scratchpad, not committed) covering the edge-case inputs in the table below. |

## Summary

`SIGN_UP_MAX_PER_IP` (the constant) becomes `Settings.signup_max_per_ip` (`SIGNUP_MAX_PER_IP`, default 10, `ge=1`). A `model_validator(mode="after")` refuses any value other than 10 unless `APP_ENV == "local"`. The only reader of the cap (`auth/service.py:457`) now uses the setting. The value comes only from the process environment through `Settings`, and no request input can reach it. The default is 10. `test`, `preview`, `staging` and `production` all refuse other values at startup, and `test_signup_max_per_ip_refused_outside_local` proves it (4 envs × 4 values). The guard fails closed in every case I tried.

### Bypass probe (APP_ENV=production unless noted; all values read through `load_settings()`)

| Input | Result |
|---|---|
| unset | 10 |
| `10`, `10.0`, ` 10 ` | 10 (accepted; equals the default, so harmless) |
| `100`, `100.0`, ` 100 `, `100\n`, `+100`, `1_00` | refused by the model validator |
| `0x64`, `1e2`, `10.5`, `true`, full-width `１００` | refused as not an integer |
| env var name `signup_max_per_ip`, `Signup_Max_Per_Ip` = 100 | read case-insensitively, so it is still refused (no casing bypass) |
| `APP_ENV` = `LOCAL`, `Local`, ` local`, `dev`, empty, or unset | refused (`app_env` is a required `Literal`) |

Every input that coerces to 10 is equivalent to the default. Every input that coerces to anything else is refused unless the environment is exactly `local`. Unknown or unset `APP_ENV` cannot reach the relaxed branch because the settings fail to load.

### Other checks
- **Single reader:** `grep` finds `signup_ip` / the cap only at `backend/app/modules/auth/service.py:457`. `settings` comes from `SettingsDep = Depends(get_settings)` in the router. Login, reset and sign-up-notice limits (`LOGIN_*`, `RESET_*`, `SIGN_UP_NOTICE_MAX`, `SIGN_UP_WINDOW_S`) are unchanged.
- **conftest pin:** `tests/conftest.py` sets `APP_ENV=test` and `SIGNUP_MAX_PER_IP=10`. Without the pin, the `.env` value of 100 would make settings refuse to load under `test`, so the pin is needed. It also keeps `test_sign_up_rate_limit_per_ip` (10 allowed, 11th gets 429) exercising the real default. `test_settings.py`'s `clean_env` removes the variable, so the settings tests are not masked either. The new `test_sign_up_rate_limit_uses_the_setting` uses `model_copy` (skipping validation) only to prove that the service reads the setting. The `app` fixture is per-test, so the override doesn't leak.
- **Deployment seeding:** `.github/DEPLOYMENT.md` and S0-011 deployments don't exist yet. `vercel.json` holds only `crons: []`. The only `cp .env.example .env` is in CI (`.github/actions/setup-stack`) and the compose/README local setup, both `APP_ENV=local`, which is intended. If someone seeded a deployed environment from `.env.example` and set a real `APP_ENV`, startup would already fail on the public `SECRET_KEY`, `DEV_LOGIN=true` and, now, `SIGNUP_MAX_PER_IP=100`. That fails closed. The remaining risk is someone deploying with `APP_ENV=local`. That risk existed before this change and already disables far more (dev-login, secure cookies). See A-2.
- **Expect timeout of 15 s:** this setting only changes how long retrying web-first assertions poll. An assertion that eventually becomes true passes either way, and one that never does still fails, just later. Negative assertions (`not.toBeVisible`) still pass as soon as the condition holds, and non-retrying assertions (`expect(n).toBeLessThanOrEqual`) are unaffected. The test timeout is still Playwright's 30 s default. The change doesn't hide real failures; it only makes failures slower to report. See A-3.

## Blocking findings

None.

## Advisory findings

| # | File:line | Suggestion |
|---|---|---|
| A-1 | `docs/tickets/S0-011-vercel-deployment-previews-staging.md:184-202` (env matrix that becomes `.github/DEPLOYMENT.md`, AC9) | Add a `SIGNUP_MAX_PER_IP` row marked **unset / never** for Preview, staging and Production, next to the `DEV_LOGIN` row. The app already refuses other values, but the matrix is what an operator reads when setting up Vercel. The owner is the PM/CTO, who should fold it in when S0-011 is picked up. |
| A-2 | `backend/app/core/config.py:38` (pre-existing, not introduced here) | Defence in depth for every local-only switch: refuse `APP_ENV=local` (and `test`) when Vercel's system variable `VERCEL` (or `VERCEL_ENV`) is present. Then a mis-set `APP_ENV` on Vercel can't quietly turn on dev-login, insecure cookies, inline jobs or the raised sign-up cap. Suggest a follow-up chore with S0-011. |
| A-3 | `e2e/playwright.config.ts:16`, `e2e/tests/contacts.spec.ts:14,33,38,57` | The 15 s global expect timeout is acceptable. The per-call `timeout: 20_000` overrides in `contacts.spec.ts` are now mostly redundant, so consider removing them or making them the documented exception. If cold Vite compiles are the cause, a warm-up step (one `page.goto` per main route in a `globalSetup`) would let the default go back down and keep failure feedback fast. Two 15 s waits in one test can also hit the 30 s test timeout. If that shows up as flakiness, set `timeout` explicitly rather than raising `expect` further. |
| A-4 | `backend/app/core/config.py:70` | Optional: add an upper bound (e.g. `le=10_000`) so a typo in a local `.env` can't effectively disable the limit even locally. This has no security impact, because only local is affected. |

## Required-property coverage

| Property | Met? | Evidence |
|---|---|---|
| Higher limit never applies in a deployed environment | yes | The model validator, plus the probe table above (preview, staging and production refuse) |
| Comes only from an explicit server setting, never from client input | yes | It is read only from `Settings`; no header, query or body field feeds it (`service.py:457`) |
| Default is 10/hour | yes | `test_signup_max_per_ip_defaults_to_10` (all 5 envs) and `test_sign_up_rate_limit_per_ip` (11th gets 429) |
| Startup refuses another value on test, preview, staging and production | yes | `test_signup_max_per_ip_refused_outside_local` (4 envs × 100/11/9/1) |
| Invalid values rejected | yes | `test_signup_max_per_ip_rejects_invalid_values` (`0`, `-5`, `abc`, `1e3`, Arabic-Indic digits, empty) |
| Unset or unknown `APP_ENV` fails closed | yes | `app_env` is a required `Literal` (verified by probe). There is no dedicated test, but existing settings tests cover a missing `APP_ENV`. |
| Service uses the setting, not a constant | yes | `test_sign_up_rate_limit_uses_the_setting` (limit 3, 4th gets 429) |
| Other auth rate limits untouched | yes | The diff removes only `SIGN_UP_MAX_PER_IP`; the other constants are unchanged |
