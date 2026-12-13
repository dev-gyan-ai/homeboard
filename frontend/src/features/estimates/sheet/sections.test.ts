import { makeLine } from "./testData";
import { partitionLines } from "./sections";

describe("partitionLines", () => {
  it("splits standard and allowance lines by group from optional and alternate lines", () => {
    const a = makeLine({ id: "a" });
    const b = makeLine({ id: "b", line_type: "allowance" });
    const c = makeLine({ id: "c", group_id: "g2" });
    const o = makeLine({ id: "o", line_type: "optional" });
    const alt = makeLine({ id: "alt", line_type: "alternate" });
    const parts = partitionLines([a, b, c, o, alt]);
    expect(parts.byGroup.get(a.group_id)?.map((l) => l.id)).toEqual(["a", "b"]);
    expect(parts.byGroup.get("g2")?.map((l) => l.id)).toEqual(["c"]);
    expect(parts.optional.map((l) => l.id)).toEqual(["o"]);
    expect(parts.alternates.map((l) => l.id)).toEqual(["alt"]);
  });
});
