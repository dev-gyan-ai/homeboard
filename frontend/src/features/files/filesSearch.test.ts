import { validateFilesSearch } from "./filesSearch";

describe("Files tab URL search (S1-011)", () => {
  it("keeps valid values", () => {
    expect(
      validateFilesSearch({
        folder: "0198f0a0-0000-7000-8000-00000000f0f0",
        view: "photos",
        q: " plans ",
        kind: "image",
      }),
    ).toEqual({
      folder: "0198f0a0-0000-7000-8000-00000000f0f0",
      view: "photos",
      q: "plans",
      kind: "image",
    });
  });

  it("drops bad values instead of failing the page", () => {
    expect(
      validateFilesSearch({ folder: "../etc", view: "grid", q: "   ", kind: "exe", other: 1 }),
    ).toEqual({});
  });
});
