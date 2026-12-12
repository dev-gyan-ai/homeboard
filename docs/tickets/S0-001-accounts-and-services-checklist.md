# S0-001: Accounts and external services checklist (human task)

| Field | Value |
|---|---|
| Status | approved |
| Sprint / Phase | S0 / Phase 0 Foundation |
| MVP module | Groundwork (accounts) |
| Size | M (elapsed time mostly waiting on Apple and domain DNS; not developer work) |
| Dependencies | none |
| Branch | none (no code; done by the human owner, not by agents) |

---

## User story
As the **project owner**, I want **every third-party account and credential set up and recorded safely**, so that **agents and developers can wire staging and production without waiting on sign-ups**.

## Context
Roadmap Phase 0 "Accounts" row. Apple Developer enrollment can take days and is a named risk, so start it in week 1. **Agents must not perform or fake this ticket.** Local development never needs these accounts (every service has a container stand-in), so S0-002 to S0-009 are not blocked by it. Only S0-011 (Vercel/staging) and real Google/Apple sign-in on staging need it. Credentials go into Vercel Environment Variables or a password manager, never into the repo.

## Acceptance criteria
Each item is ticked by the human, with the date, in this file.
- [x] AC0: Choose and register the product domain. **Done 2026-12-11: `homeboard.live`.**
- [x] AC1: A domain is owned, and DNS is controllable. Subdomains `app.` (production) and `staging.` are chosen. *Chosen: `app.homeboard.live` (production), `staging.homeboard.live` (staging). Confirmed by the human 2026-12-12: registered at GoDaddy, DNS managed there (ns31/ns32.domaincontrol.com). A GoDaddy-default `_dmarc` TXT record already exists; edit it rather than adding a second one.*
- [ ] AC2: Vercel **Pro** team exists, and the GitHub repo can be connected to it.
- [ ] AC3: Neon is connected through the Vercel Marketplace as three projects (production, staging, preview), and both pooled and direct connection strings are available for each.
- [ ] AC4: Upstash (Redis and QStash) is connected through the Vercel Marketplace.
- [ ] AC5: A Cloudflare R2 account has a private bucket per environment and an access key pair.
- [ ] AC6: Resend is connected, and the sending domain shows SPF, DKIM and DMARC as verified.
- [ ] AC7: A Stripe account is in **test mode** only, with an API key and a webhook secret. Live mode is not activated.
- [x] AC8: *(Redirect URLs set up by the human 2026-12-11; client ID and secret kept out of the repo.)* A Google Cloud OAuth client exists with redirect URLs for `http://localhost`, the staging domain and the production domain.
- ~~AC9: Apple Developer Program enrollment is complete, with a Services ID, a key (key ID and team ID) and the staging redirect URL registered. Domain verification for Apple's private email relay is started.~~ *Deferred: Apple sign-in is out of Sprint 0 (2026-12-11).*
- [ ] AC10: A Sentry project exists (backend and frontend DSNs). Sentry is in scope; the DSN stays optional in every environment (the app runs without it).
- [ ] AC11: A GitHub repository exists with `main` protected (PR required, CI required, one review).
- [ ] AC12: Every credential is stored in Vercel Environment Variables (Preview, Production, Development as appropriate) or a team password manager. A checklist of the variable **names** (not values) is added under "Build notes" for S0-011.
- [ ] AC13: A scan of the git history (`gitleaks`) finds no secrets.

## Technical note (cto-architect)
These are the environment variable **names** the code will read, for the AC12 checklist. Never record the values here. The status stays `draft`, because this is a human task. The per-environment matrix (Preview, the `staging` custom environment, Production) lives in S0-011 and `.github/DEPLOYMENT.md`. For AC12, "Development" stays empty (local uses `.env`), and **`staging` is a Vercel custom environment** that needs its own values.

| Service | Variable names | Notes |
|---|---|---|
| App | `APP_ENV` (`preview` / `staging` / `production`), `APP_BASE_URL`, `CLIENT_IP_HEADER=x-real-ip`, `CRON_SECRET`, `SECRET_KEY` (S0-006) | `APP_BASE_URL` is `https://staging.homeboard.live` or `https://app.homeboard.live`, so it waits on AC0/AC1; leave it unset on Preview (derived from the branch URL). Generate each secret at random, at least 32 bytes, different per environment. Vercel sends `CRON_SECRET` to cron calls automatically |
| Neon | `DATABASE_URL` (pooled), `DATABASE_URL_UNPOOLED` (direct) | Three projects (AC3): `builders-production` → Production, `builders-staging` → `staging`, `builders-preview` → Preview (branch per preview). Each integration injects the **same two names** into its own environment. Keep them as they are |
| Upstash Redis | `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN` (`KV_REST_API_URL` / `KV_REST_API_TOKEN` also accepted) | Whichever names the integration creates; nonprod for Preview and staging, prod for Production |
| Upstash QStash | `QSTASH_URL`, `QSTASH_TOKEN`, `QSTASH_CURRENT_SIGNING_KEY`, `QSTASH_NEXT_SIGNING_KEY`; `JOBS_PROTECTION_BYPASS_SECRET` (Preview and staging only) | Needed from Phase 0: auth emails go through QStash (S0-006, S0-011). The bypass value is the Vercel `qstash-jobs` bypass secret |
| Vercel bypass secrets | `VERCEL_AUTOMATION_BYPASS_SECRET` (set by Vercel; copied into GitHub secrets for the smoke job) | Create three named Protection Bypass for Automation secrets: the default one, `apple-callback-staging` and `qstash-jobs` (S0-011) |
| Cloudflare R2 | `S3_ENDPOINT_URL` and `S3_PUBLIC_ENDPOINT_URL` (both `https://<account_id>.r2.cloudflarestorage.com`), `S3_REGION=auto`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | One bucket and key pair per environment |
| Resend | `RESEND_API_KEY`, `EMAIL_FROM` | |
| Stripe (test) | `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET` | The publishable key comes later as `VITE_STRIPE_PUBLISHABLE_KEY` |
| Google | `GOOGLE_OIDC_ISSUER=https://accounts.google.com`, `GOOGLE_OIDC_CLIENT_ID`, `GOOGLE_OIDC_CLIENT_SECRET` | |
| Apple | `APPLE_OIDC_ISSUER=https://appleid.apple.com`, `APPLE_OIDC_CLIENT_ID` (the Services ID), `APPLE_OIDC_TEAM_ID`, `APPLE_OIDC_KEY_ID`, `APPLE_OIDC_PRIVATE_KEY` (contents of the `.p8`); `APPLE_OIDC_REDIRECT_URI` (staging only) | Google and Apple variables stay unset on Preview |
| Sentry | `SENTRY_DSN` (backend), `VITE_SENTRY_DSN` (frontend, build-time) | Optional in every environment (AC10) |

**Redirect URLs (AC8, AC9; they need the domain from AC0/AC1):**
- The callback path is `/api/v1/auth/oidc/{provider}/callback` (S0-008): `https://staging.homeboard.live/api/v1/auth/oidc/google/callback`, the same on `app.`, and the same pattern for `apple`.
- **Staging Apple only:** register `https://staging.homeboard.live/api/v1/auth/oidc/apple/callback?x-vercel-protection-bypass=<apple-callback-staging secret>`, and put the same URL in `APPLE_OIDC_REDIRECT_URI` (S0-011 AC8a). Try this registration first: if Apple refuses a query string, tell the cto-architect before going further.
- The local Google redirect must use the **web** origin `http://localhost:5173/api/v1/auth/oidc/google/callback` (the Vite proxy forwards `/api`), not port 8000.

**Verification:** each AC is ticked with its date by the human. There are no automated tests for this ticket. AC3 to AC6 are proven again by S0-011's first deployments, and AC13 by `make secrets-scan` (and the CI `secrets-scan` job from S0-010).
## Out of scope
- Stripe live mode and Connect activation (Phase 2).
- Twilio, PostHog, QuickBooks accounts (later phases).
- Any code or configuration change in the repo.
