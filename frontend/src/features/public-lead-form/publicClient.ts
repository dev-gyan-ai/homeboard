import createClient from "openapi-fetch";
import type { paths } from "@/api/schema";

/**
 * Client for the public, unauthenticated endpoints (S1-006). Same generated `paths` as `api`, but
 * with no middleware (no CSRF fetch, no refresh on 401, no `X-Organization-Id`) and
 * `credentials: "omit"`, so a framed form never sends or receives builder-app cookies.
 * `fetch` is late-bound so tests can stub `globalThis.fetch`.
 */
export const publicApi = createClient<paths>({
  baseUrl: globalThis.location.origin,
  credentials: "omit",
  fetch: (request) => globalThis.fetch(request),
});
