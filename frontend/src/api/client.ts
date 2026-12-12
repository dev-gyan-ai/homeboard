import createClient, { type Middleware } from "openapi-fetch";
import type { paths } from "./schema";

// The only way the app talks to /api. `fetch` is late-bound so tests can stub globalThis.fetch.
export const api = createClient<paths>({
  baseUrl: globalThis.location.origin,
  fetch: (request) => globalThis.fetch(request),
});

const UNSAFE_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);
const ME_PATH = "/api/v1/auth/me";
const REFRESH_PATH = "/api/v1/auth/refresh";
const REFRESHED_AT_KEY = "bm.refreshedAt";
const REFRESH_FRESH_MS = 5000;

// A 401 from these never triggers a refresh: they are the auth flow itself.
const NO_REFRESH_EXACT = new Set([
  "/api/v1/auth/sign-in",
  "/api/v1/auth/sign-up",
  REFRESH_PATH,
  "/api/v1/auth/sign-out",
  "/api/v1/auth/csrf",
  "/api/v1/auth/email/verify",
  "/api/v1/auth/password/forgot",
  "/api/v1/auth/password/reset",
  "/api/v1/auth/magic-link",
  "/api/v1/auth/magic-link/consume",
  "/api/v1/auth/dev-login",
]);

export function readCookie(name: string): string | undefined {
  for (const part of document.cookie.split(";")) {
    const [key, ...rest] = part.trim().split("=");
    if (key === name) return decodeURIComponent(rest.join("="));
  }
  return undefined;
}

/**
 * Secure pages (https) use only `__Host-csrf_token`; plain http (local and test) uses only
 * `csrf_token`. Never falling back across the two means a planted unprefixed cookie on an https
 * page is ignored, so the client fetches /csrf instead of echoing a token the server rejects.
 */
export function readCsrfToken(): string | undefined {
  const name = globalThis.location.protocol === "https:" ? "__Host-csrf_token" : "csrf_token";
  return readCookie(name) || undefined;
}

export const ORG_HEADER = "X-Organization-Id";

let requestOrganizationId: string | null = null;

/**
 * The organization this tab works in, sent as `X-Organization-Id` on every request that does
 * not set the header itself. It is only a selector: the server checks the membership.
 * Kept in memory per tab (see features/orgs/activeOrg.ts), so another tab's switch can never
 * redirect this tab's writes.
 */
export function setRequestOrganization(id: string | null): void {
  requestOrganizationId = id;
}

let csrfInflight: Promise<void> | null = null;

async function ensureCsrfCookie(): Promise<void> {
  if (readCsrfToken()) return;
  csrfInflight ??= api
    .GET("/api/v1/auth/csrf")
    .then(() => undefined)
    .finally(() => {
      csrfInflight = null;
    });
  await csrfInflight;
}

let onSessionExpired: (() => void) | undefined;

/** Registered once in main.tsx; called when a refresh fails after a 401. */
export function setOnSessionExpired(handler: (() => void) | undefined): void {
  onSessionExpired = handler;
}

/**
 * ok: new cookies are in place. expired: the server refused the refresh token (a 401), so the
 * session is dead. unavailable: network error, 5xx or blocked storage; the session may be fine.
 */
type RefreshOutcome = "ok" | "expired" | "unavailable";

function readRefreshedAt(): number {
  try {
    return Number(globalThis.localStorage.getItem(REFRESHED_AT_KEY));
  } catch {
    return 0;
  }
}

async function runRefresh(): Promise<RefreshOutcome> {
  const stamp = readRefreshedAt();
  // Another tab refreshed moments ago: its new cookies are already ours.
  if (stamp && Date.now() - stamp < REFRESH_FRESH_MS) return "ok";
  const result = await api.POST(REFRESH_PATH);
  if (result.response.status === 401) return "expired";
  if (!result.response.ok) return "unavailable";
  try {
    globalThis.localStorage.setItem(REFRESHED_AT_KEY, String(Date.now()));
  } catch {
    // Storage blocked or full: only the cross-tab shortcut is lost.
  }
  return "ok";
}

let refreshInflight: Promise<RefreshOutcome> | null = null;

/** Single-flight refresh: concurrent callers share one promise (and one lock across tabs). */
export function refreshOnce(): Promise<RefreshOutcome> {
  refreshInflight ??= (async (): Promise<RefreshOutcome> => {
    try {
      // Web Locks (when available) serialise the refresh across tabs; jsdom has none.
      const locks = (globalThis.navigator as { locks?: LockManager }).locks;
      return locks ? await locks.request("auth-refresh", runRefresh) : await runRefresh();
    } catch {
      return "unavailable";
    } finally {
      refreshInflight = null;
    }
  })();
  return refreshInflight;
}

/** The handler is app code: whatever it does, it must never break the caller's request. */
function notifySessionExpired(pathname: string): void {
  // /me is the guard's own probe: the guard redirects, so it must not also navigate.
  if (pathname === ME_PATH) return;
  try {
    onSessionExpired?.();
  } catch {
    // Swallowed on purpose; the original 401 is still returned to the caller.
  }
}

const retryCopies = new WeakMap<Request, Request>();

function shouldRefresh(pathname: string): boolean {
  return !NO_REFRESH_EXACT.has(pathname);
}

function applyCsrf(request: Request): void {
  const token = readCsrfToken();
  if (token) request.headers.set("X-CSRF-Token", token);
}

/**
 * A refresh in another tab rotates the csrf_token cookie, so a request that read the old value
 * can be rejected with csrf_failed. Re-read the cookie (fetching it if missing) and retry once.
 * The retry goes straight to fetch, so a second csrf_failed is returned, never retried again.
 */
async function retryAfterCsrfFailure(request: Request, response: Response): Promise<Response> {
  const copy = retryCopies.get(request);
  if (!copy || !UNSAFE_METHODS.has(request.method)) return response;
  let code: unknown;
  try {
    const body = (await response.clone().json()) as { error?: { code?: unknown } };
    code = body.error?.code;
  } catch {
    return response;
  }
  if (code !== "csrf_failed") return response;
  await ensureCsrfCookie();
  const retry = copy.clone();
  applyCsrf(retry);
  return globalThis.fetch(retry);
}

export const authMiddleware: Middleware = {
  async onRequest({ request }) {
    // An explicit header (a query bound to one organization) wins over the tab's default.
    if (requestOrganizationId && !request.headers.has(ORG_HEADER)) {
      request.headers.set(ORG_HEADER, requestOrganizationId);
    }
    if (UNSAFE_METHODS.has(request.method)) {
      await ensureCsrfCookie();
      applyCsrf(request);
    }
    retryCopies.set(request, request.clone());
    return request;
  },
  async onResponse({ request, response }) {
    if (response.status === 403) return retryAfterCsrfFailure(request, response);
    if (response.status !== 401) return response;
    const pathname = new URL(request.url).pathname;
    if (!shouldRefresh(pathname)) return response;
    const copy = retryCopies.get(request);
    if (!copy) return response;
    const outcome = await refreshOnce();
    if (outcome === "ok") {
      // The refresh rotated the CSRF cookie; send the new value on the retry.
      const retry = copy.clone();
      if (UNSAFE_METHODS.has(retry.method)) applyCsrf(retry);
      const retried = await globalThis.fetch(retry);
      if (retried.status === 401) notifySessionExpired(pathname);
      return retried;
    }
    if (outcome === "expired") notifySessionExpired(pathname);
    return response;
  },
};

api.use(authMiddleware);
