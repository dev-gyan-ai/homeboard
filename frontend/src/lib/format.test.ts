import { formatBytes, formatDateTime } from "./format";

describe("formatBytes (S1-011 AC4)", () => {
  it.each([
    [0, "0 B"],
    [512, "512 B"],
    [1023, "1023 B"],
    [1024, "1 KB"],
    [1536, "1.5 KB"],
    [3 * 1024 * 1024, "3 MB"],
    [3.25 * 1024 * 1024, "3.3 MB"],
    [42.4 * 1024 * 1024, "42 MB"],
    [100 * 1024 * 1024, "100 MB"],
    [1024 * 1024 - 1, "1 MB"],
    [5 * 1024 ** 3, "5 GB"],
  ])("%d bytes reads %s", (bytes, text) => {
    expect(formatBytes(bytes)).toBe(text);
  });

  it("shows nothing for impossible sizes", () => {
    expect(formatBytes(-1)).toBe("");
    expect(formatBytes(Number.NaN)).toBe("");
  });
});

describe("formatDateTime", () => {
  it("uses the organization's zone", () => {
    expect(formatDateTime("2026-12-12T15:04:00Z", "America/New_York")).toMatch(
      /^Dec 12, 2026, 10:04\sAM$/,
    );
    expect(formatDateTime("2026-12-12T15:04:00Z", "America/Los_Angeles")).toMatch(/7:04\sAM$/);
  });

  it("falls back for an unknown zone and is empty for a bad date", () => {
    expect(formatDateTime("2026-12-12T15:04:00Z", "Not/AZone")).toMatch(/^Dec 12, 2026/);
    expect(formatDateTime("not a date")).toBe("");
  });
});
