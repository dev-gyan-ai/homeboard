export class ApiError extends Error {
  readonly status: number;
  readonly code: string | undefined;
  readonly requestId: string | undefined;
  readonly body: unknown;
  /** Seconds from the Retry-After header (429 responses). */
  readonly retryAfter: number | undefined;

  constructor(init: {
    status: number;
    message: string;
    code?: string | undefined;
    requestId?: string | undefined;
    body: unknown;
    retryAfter?: number | undefined;
  }) {
    super(init.message);
    this.name = "ApiError";
    this.status = init.status;
    this.code = init.code;
    this.requestId = init.requestId;
    this.body = init.body;
    this.retryAfter = init.retryAfter;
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

function parseRetryAfter(response: Response): number | undefined {
  const raw = response.headers.get("Retry-After");
  if (raw === null) return undefined;
  const seconds = Number(raw);
  return Number.isFinite(seconds) && seconds >= 0 ? seconds : undefined;
}

/** Field-level errors from the error envelope (`details[]`). */
export function errorDetails(
  err: ApiError,
): { field: string | undefined; message: string; code: string | undefined }[] {
  const body = err.body;
  if (!isRecord(body) || !isRecord(body["error"])) return [];
  const details = body["error"]["details"];
  if (!Array.isArray(details)) return [];
  const out: { field: string | undefined; message: string; code: string | undefined }[] = [];
  for (const item of details as unknown[]) {
    if (!isRecord(item) || typeof item["message"] !== "string") continue;
    out.push({
      field: typeof item["field"] === "string" ? item["field"] : undefined,
      message: item["message"],
      code: typeof item["code"] === "string" ? item["code"] : undefined,
    });
  }
  return out;
}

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
    retryAfter: parseRetryAfter(result.response),
  });
}

/** Like `unwrap`, for endpoints that return a JSON body: an empty body is an error. */
export function unwrapJson<D, E>(result: FetchResult<D, E>): NonNullable<D> {
  const data = unwrap(result);
  if (data === undefined || data === null) {
    throw new ApiError({
      status: result.response.status,
      message: "The server returned an empty response.",
      body: undefined,
    });
  }
  return data;
}
