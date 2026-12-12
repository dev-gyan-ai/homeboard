import { parseProjectsSearch } from "./search";

describe("projects URL state (S1-008 design)", () => {
  it("keeps valid statuses in workflow order without duplicates", () => {
    expect(parseProjectsSearch({ status: ["closed", "in_progress", "closed"] })).toEqual({
      status: ["in_progress", "closed"],
    });
  });

  it("drops malformed values instead of failing the page", () => {
    expect(parseProjectsSearch({ status: ["nope"], q: 5, new: "maybe" })).toEqual({});
    expect(parseProjectsSearch({ status: [] })).toEqual({});
    expect(parseProjectsSearch({ q: "x".repeat(101) })).toEqual({});
  });

  it("trims the search and drops a blank one", () => {
    expect(parseProjectsSearch({ q: "  oak  " })).toEqual({ q: "oak" });
    expect(parseProjectsSearch({ q: "   " })).toEqual({});
  });

  it("new=true opens the create dialog (S1-014's getting-started link)", () => {
    expect(parseProjectsSearch({ new: true })).toEqual({ new: true });
    expect(parseProjectsSearch({ new: "true" })).toEqual({ new: true });
    expect(parseProjectsSearch({ new: false })).toEqual({});
  });
});
