import { vi } from "vitest";
import { jsonResponse } from "./render";

export type Handler = (request: Request) => Response | Promise<Response>;

/** Stubs fetch with handlers keyed "METHOD /path"; unknown routes answer 404. */
export function stubApi(routes: Record<string, Handler>) {
  const calls: { key: string; request: Request }[] = [];
  const fetchMock = vi.fn(async (request: Request) => {
    const key = `${request.method} ${new URL(request.url).pathname}`;
    calls.push({ key, request });
    const handler = routes[key];
    return handler ? handler(request) : errorResponse(404, "not_found", "Not found");
  });
  vi.stubGlobal("fetch", fetchMock);
  return {
    fetchMock,
    calls,
    count: (key: string) => calls.filter((c) => c.key === key).length,
  };
}

export function errorResponse(
  status: number,
  code: string,
  message: string,
  extra: {
    details?: { field: string; message: string; code: string }[];
    headers?: HeadersInit;
  } = {},
): Response {
  const response = jsonResponse(
    { error: { code, message, details: extra.details ?? null, request_id: "req-1" } },
    status,
  );
  for (const [name, value] of new Headers(extra.headers)) response.headers.set(name, value);
  return response;
}

export const noContent = () => new Response(null, { status: 204 });
