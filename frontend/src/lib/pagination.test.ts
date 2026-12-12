import { cursorPageParams, flattenPages } from "./pagination";

describe("cursor pagination helpers (S1-001)", () => {
  it("starts without a cursor and follows next_cursor until it is null", () => {
    expect(cursorPageParams.initialPageParam).toBeUndefined();
    expect(cursorPageParams.getNextPageParam({ next_cursor: "abc" })).toBe("abc");
    expect(cursorPageParams.getNextPageParam({ next_cursor: null })).toBeUndefined();
  });

  it("flattens loaded pages in order", () => {
    const data = {
      pages: [
        { items: [1, 2], next_cursor: "c1" },
        { items: [3], next_cursor: null },
      ],
      pageParams: [undefined, "c1"],
    };
    expect(flattenPages(data)).toEqual([1, 2, 3]);
    expect(flattenPages<number>(undefined)).toEqual([]);
  });
});
