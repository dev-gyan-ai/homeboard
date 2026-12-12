import { formatDate } from "./dates";

describe("formatDate", () => {
  it("formats an API date in UTC, so the day never shifts with the browser's zone", () => {
    expect(formatDate("2027-03-01")).toBe("Mar 1, 2027");
    expect(formatDate("2027-12-31")).toBe("Dec 31, 2027");
  });

  it("returns anything else unchanged", () => {
    expect(formatDate("soon")).toBe("soon");
  });
});
