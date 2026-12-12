import { ApiError, unwrap } from "./errors";

describe("unwrap", () => {
  it("returns data", () => {
    expect(unwrap({ data: { a: 1 }, response: new Response() })).toEqual({ a: 1 });
  });

  it("parses the error envelope", () => {
    const error = {
      error: { code: "not_found", message: "Nope", details: null, request_id: "abc" },
    };
    try {
      unwrap({ error, response: new Response(null, { status: 404 }) });
      expect.unreachable();
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError);
      expect(err).toMatchObject({
        status: 404,
        code: "not_found",
        message: "Nope",
        requestId: "abc",
      });
    }
  });

  it("keeps non-envelope bodies on body", () => {
    const error = { status: "degraded" };
    try {
      unwrap({ error, response: new Response(null, { status: 503 }) });
      expect.unreachable();
    } catch (err) {
      expect(err).toMatchObject({ status: 503, body: error, code: undefined });
    }
  });
});

describe("unwrap with empty bodies", () => {
  it("throws ApiError for an empty-body 502 (openapi-fetch yields error undefined)", () => {
    const result = {
      data: undefined,
      error: undefined,
      response: new Response(null, { status: 502 }),
    };
    try {
      unwrap(result as never);
      expect.unreachable();
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError);
      expect(err).toMatchObject({ status: 502, code: undefined });
    }
  });

  it("succeeds for a 204 with an empty body", () => {
    const result = {
      data: undefined,
      error: undefined,
      response: new Response(null, { status: 204 }),
    };
    expect(unwrap(result as never)).toBeUndefined();
  });
});
