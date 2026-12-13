import { dayHeading, groupByDay, todayIn } from "./photoDays";
import { makeImage, makePhoto, resetFixtures } from "./mediaFixtures";

describe("photo day headings (S1-013 AC4)", () => {
  it("names today and yesterday and formats other days", () => {
    expect(dayHeading("2026-06-15", "2026-06-15")).toBe("Today");
    expect(dayHeading("2026-06-14", "2026-06-15")).toBe("Yesterday");
    expect(dayHeading("2026-05-31", "2026-06-01")).toBe("Yesterday");
    expect(dayHeading("2026-06-01", "2026-06-15")).toBe("Jun 1, 2026");
  });

  it("finds today in the organization's zone, not the browser's", () => {
    const instant = new Date("2026-06-15T02:00:00Z"); // still the 14th in New York
    expect(todayIn("America/New_York", instant)).toBe("2026-06-14");
    expect(todayIn("Europe/Berlin", instant)).toBe("2026-06-15");
    expect(todayIn("Not/AZone", instant)).toBe("2026-06-15");
  });

  it("groups neighbouring photos of the same day, keeping the server's order", () => {
    resetFixtures();
    const [a, b, c] = ["a.jpg", "b.jpg", "c.jpg"].map((n) => makeImage(n)) as [
      ReturnType<typeof makeImage>,
      ReturnType<typeof makeImage>,
      ReturnType<typeof makeImage>,
    ];
    const groups = groupByDay([
      makePhoto(a, "2026-06-02"),
      makePhoto(b, "2026-06-02"),
      makePhoto(c, "2026-06-01"),
    ]);
    expect(groups.map((g) => [g.day, g.photos.length])).toEqual([
      ["2026-06-02", 2],
      ["2026-06-01", 1],
    ]);
    expect(groupByDay([])).toEqual([]);
  });
});
