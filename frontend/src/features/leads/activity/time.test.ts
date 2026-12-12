import { isoToLocalInput, localInputToIso } from "./time";

describe("activity time helpers (org time zone)", () => {
  it("reads a datetime-local value in the given zone", () => {
    expect(localInputToIso("2026-12-01T09:30", "America/New_York")).toBe(
      "2026-12-01T14:30:00.000Z",
    );
    expect(localInputToIso("2026-07-01T09:30", "America/New_York")).toBe(
      "2026-07-01T13:30:00.000Z",
    );
    expect(localInputToIso("2026-12-12T09:00", "Pacific/Auckland")).toBe(
      "2026-12-11T20:00:00.000Z",
    );
    expect(localInputToIso("2026-12-01T09:30", "UTC")).toBe("2026-12-01T09:30:00.000Z");
  });

  it("handles DST changes", () => {
    // New York falls back on 2026-11-01: 01:30 happens twice; either instant is fine.
    expect(["2026-11-01T05:30:00.000Z", "2026-11-01T06:30:00.000Z"]).toContain(
      localInputToIso("2026-11-01T01:30", "America/New_York"),
    );
    // And springs forward on 2026-03-08: 03:30 exists (EDT).
    expect(localInputToIso("2026-03-08T03:30", "America/New_York")).toBe(
      "2026-03-08T07:30:00.000Z",
    );
  });

  it("rejects anything that isn't a datetime-local value", () => {
    expect(localInputToIso("", "America/New_York")).toBeNull();
    expect(localInputToIso("2026-12-01", "America/New_York")).toBeNull();
    expect(localInputToIso("yesterday", "America/New_York")).toBeNull();
  });

  it("writes an instant as a datetime-local value in the zone", () => {
    expect(isoToLocalInput("2026-12-02T15:00:00Z", "America/New_York")).toBe("2026-12-02T10:00");
    expect(isoToLocalInput("2026-12-11T20:00:00Z", "Pacific/Auckland")).toBe("2026-12-12T09:00");
    expect(isoToLocalInput("not a date", "America/New_York")).toBe("");
    // Unknown zone: falls back to the browser's zone rather than throwing.
    expect(isoToLocalInput("2026-12-02T15:00:00Z", "Mars/Olympus")).toMatch(/^2026-12-0\dT/);
  });
});
