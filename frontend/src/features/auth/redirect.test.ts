import { safeRedirect } from "./redirect";

describe("safeRedirect (AC12)", () => {
  it.each([
    ["/projects/1?tab=2#x", "/projects/1?tab=2#x"],
    ["/", "/"],
    [undefined, "/"],
    [null, "/"],
    ["", "/"],
    ["//evil.com", "/"],
    ["/\\evil.com", "/"],
    ["https://evil.com", "/"],
    ["javascript:alert(1)", "/"],
    ["relative/path", "/"],
    ["/\t/evil.com", "/"],
    [`/${"a".repeat(2000)}`, "/"],
  ])("safeRedirect(%j) -> %j", (input, expected) => {
    expect(safeRedirect(input)).toBe(expected);
  });
});
