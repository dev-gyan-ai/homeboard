# Review: S0-006 (frontend half), round 2

| Field | Value |
|---|---|
| Verdict | APPROVE |
| Branch / commit | `ticket/S0-006-auth-email-password`, uncommitted working tree on top of `bc2fd3a` (`frontend/**` only) |
| Reviewed | 2026-12-12 |
| Checks run | In Docker (`docker compose run --rm --no-deps web ...`): `npm test` gave **95 passed in 16 files**; `typecheck`, `lint` (`--max-warnings=0`) and `format:check` were clean. I ran two throwaway probes; nothing was added to the repo. **(1) Router probe.** I ran the handler's exact expression (`router.state.location.href`, then `navigate({ to: "/sign-in", search: { redirect: href } })`) with the installed `@tanstack/react-router` 1.171.0, using `buildLocation` and `parseLocation`, for four URLs: `/jobs?tab=1#notes`, `/jobs`, `/jobs?q=a%20b&tab=%2F%2Fx` and `/jobs?redirect=%2Fother`. It never throws. The sign-in URL is fully encoded (for example `/sign-in?redirect=%2Fjobs%3Ftab%3D1%23notes`), and the parsed `redirect` equals the original `href` in all four cases, including the hash and a nested `redirect`. **(2) StrictMode probe of the A9 stash.** This was a vitest file run in a copy of `frontend/` inside the container. Under `<StrictMode>`, the token survives the double initializer, the fragment is stripped at once, and a later mount of the same path with no fragment gets no token (the stash is cleared on unmount). A rerender keeps the token. A different page that mounts while the first is still mounted doesn't inherit it. 3/3 passed. |

## Round 1 findings
| # | Status | Verification |
|---|---|---|
| B1 | **Fixed** | `features/auth/sessionExpired.ts:16-21` uses `router.state.location.href` and has no cast. `notifySessionExpired` (`api/client.ts:183-191`) wraps the handler in `try/catch`, so the caller always gets the original 401. The router probe above confirms a lossless round trip. `sessionExpired.test.tsx` drives the **real** handler: a builder page at `/?tab=1` gets a 401, the refresh gets a 401, the app lands on `/sign-in` with `redirect: "/?tab=1"`, `me` is `null`, the call resolves with a 401, and sign-in returns to `{ tab: 1 }`. It also checks that nothing happens on an auth page. `client.refresh.test.ts` "an exception thrown by the session handler never escapes the request" covers the guard. |
| A1 | Fixed | `RefreshOutcome` is `ok`, `expired` or `unavailable`. Only a refresh 401 calls `notifySessionExpired`. A 5xx, a network error (the `catch` in `refreshOnce`) or a storage error returns the original 401 and keeps the session. Both `localStorage` calls are wrapped in `try`. Tested ("keeps the user signed in when the refresh hits a 5xx or a network error"). |
| A2 | Noted in Build notes | Accepted. Bounded: one extra request, no loop. |
| A3 | Fixed | Tests cover a stamp under 5 s (skips `/refresh` and still retries), a stamp over 5 s (refreshes and writes a new stamp), and the refresh running inside `locks.request("auth-refresh", …)`. |
| A4 | Fixed | `NO_REFRESH_EXACT` lists `password/forgot` and `password/reset`, and the prefix rule is gone. Tested for `password/reset`. |
| A5 | Fixed | `useResetPassword.onSuccess` sets `me` to `null`. Tested. |
| A6 | Noted in Build notes | Accepted for now. |
| A7 | Noted in Build notes | Accepted for now. |
| A8 | Closed | The orchestrator recorded a desktop check at 1280x800 in the ticket. |
| A9 | Fixed | `readAndStripToken` strips the fragment inside the state initializer, so the hash is gone before any child effect (the verify auto-submit) runs. See the stash analysis below. |

## A9 stash: leaks and stale tokens
- **Leak:** the module-level `stash` holds the plaintext token only while the page is mounted; the unmount cleanup clears it, and the probe confirms this. While the page is mounted, the token also sits in React state, so the stash adds no new exposure. It's never logged, and Sentry scrubbing is unchanged.
- **Stale token across mounts:** the probe found none. The only stash read is guarded by `stash.pathname === pathname`. On a route change, React renders the new page before it runs the old page's cleanup, so the guard is what stops `/verify-email` from inheriting a `/reset-password` token, and it does (verified). StrictMode's effect replay clears the stash after the state is already captured, which is harmless (verified).
- **Theoretical residue (advisory A10 below):** if a render that ran the initializer is thrown away before commit (Suspense or a concurrent interruption), no cleanup runs. A later mount of the **same** path without a fragment, in the same tab, would then reuse that token. It would be the same user's own, already-stripped link from the same tab, so this isn't a security issue. Today's routes don't suspend, so it can't happen now.

## Blocking findings
None.

## Advisory findings (new this round)
| # | File:line | Suggestion |
|---|---|---|
| A10 | `frontend/src/features/auth/useFragmentToken.ts:28-38` | Optional hardening: clear `stash` once it has been read for the second time, or key it to `history.state.key`, so a discarded render can't leave a token behind for a later mount of the same path. There's no current trigger (see above). |
| A11 | `frontend/src/features/auth/useFragmentToken.ts:41-49` | A fragment-only change on an already-mounted verify or reset page (pasting a second link into the same tab) neither remounts the page nor strips the new fragment, so the old token is used and the new one stays in the address bar. This was already the case in round 1. Either key the page on the token or listen for `hashchange`. Low priority, because email links open as full page loads. |

## Acceptance-criteria coverage (frontend parts)
| AC | Covered by test? | Notes |
|---|---|---|
| AC1 (UI) | yes | `forms.test.tsx` "SignUpForm (AC1, AC2)". |
| AC2 (UI) | yes | `forms.test.tsx`: inline password rules, server 422 mapping, friendly email text, `check_email` neutral text. |
| AC8 (UI) | yes | `forms.test.tsx` "ResetPasswordForm": fragment read and stripped, cached user cleared after reset, `token_*` states, no-token state. |
| AC9 (UI) | yes | `EmailVerificationBanner.test.tsx`; `forms.test.tsx` "VerifyEmailStatus". |
| AC12: screens and states | yes | `forms.test.tsx`. The orchestrator recorded both 375 px and 1280 px browser checks. |
| AC12: guard and return after sign-in | yes | `authGuard.test.tsx`, `redirect.test.ts`. |
| AC12: silent refresh on 401 | yes | `client.refresh.test.ts` covers refresh then retry, single-flight, exact exclusions, only a 401 signs out, a thrown handler never escapes, and the cross-tab stamp and Web Lock. `sessionExpired.test.tsx` covers the real handler end to end. |
| AC7 (client side) | yes | `client.csrf.test.ts`. |
