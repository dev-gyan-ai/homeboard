export class ApiError extends Error {
  readonly status: number;
  readonly code: string | undefined;
  readonly requestId: string | undefined;
  readonly body: unknown;

  constructor(init: {
    status: number;
    message: string;
    code?: string | undefined;
    requestId?: string | undefined;
    body: unknown;
  }) {
    super(init.message);
    this.name = "ApiError";
    this.status = init.status;
    this.code = init.code;
    this.requestId = init.requestId;
    this.body = init.body;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function parseEnvelope(
  body: unknown,
): { code: string; message: string; request_id: string } | undefined {
  if (!isRecord(body) || !isRecord(body["error"])) return undefined;
  const { code, message, request_id } = body["error"];
  if (typeof code !== "string" || typeof message !== "string") return undefined;
  return {
    code,
    message,
    request_id: typeof request_id === "string" ? request_id : "",
  };
}

type FetchResult<D, E> =
  { data: D; error?: never; response: Response } | { data?: never; error: E; response: Response };

/** Returns `data`, or throws an ApiError built from the error envelope (or the raw body). */
export function unwrap<D, E>(result: FetchResult<D, E>): D {
  // Judge success by the HTTP status: openapi-fetch gives error === undefined for empty non-2xx bodies.
  if (result.response.ok) return result.data as D;
  const envelope = parseEnvelope(result.error);
  throw new ApiError({
    status: result.response.status,
    message: envelope?.message ?? `Request failed with status ${result.response.status}`,
    code: envelope?.code,
    requestId: envelope?.request_id || undefined,
    body: result.error,
  });
}
