import createClient from "openapi-fetch";
import type { paths } from "./schema";

// The only way the app talks to /api. `fetch` is late-bound so tests can stub globalThis.fetch.
export const api = createClient<paths>({
  baseUrl: globalThis.location.origin,
  fetch: (request) => globalThis.fetch(request),
});
