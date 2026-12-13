import { buildTree, filterTree, selfAndDescendantIds, visibleRows } from "./tree";
import { TREE, concrete, footings, framing, makeCode } from "./testData";

describe("cost code tree helpers (S2-002 AC1, AC11)", () => {
  it("nests children under their parent, keeping the server order", () => {
    const roots = buildTree(TREE);
    expect(roots.map((n) => n.code.code)).toEqual(["03", "06"]);
    expect(roots[0]?.children.map((n) => n.code.code)).toEqual(["03-100", "03-200"]);
  });

  it("treats a code whose parent is missing as a root", () => {
    const orphan = makeCode({ id: "x1", code: "09", parent_id: "gone", depth: 2 });
    expect(buildTree([orphan]).map((n) => n.code.id)).toEqual(["x1"]);
  });

  it("search keeps the parents of matches and opens them", () => {
    const { nodes, expand } = filterTree(buildTree(TREE), "FOOT");
    expect(nodes).toHaveLength(1);
    expect(nodes[0]?.code.id).toBe(concrete.id);
    expect(nodes[0]?.children.map((n) => n.code.id)).toEqual([footings.id]);
    expect([...expand]).toEqual([concrete.id]);
  });

  it("matches on code as well as name, and an empty query keeps everything", () => {
    expect(filterTree(buildTree(TREE), "06").nodes.map((n) => n.code.id)).toEqual([framing.id]);
    expect(filterTree(buildTree(TREE), "  ").nodes).toHaveLength(2);
    expect(filterTree(buildTree(TREE), "zzz").nodes).toHaveLength(0);
  });

  it("hides the children of collapsed rows", () => {
    const rows = visibleRows(buildTree(TREE), (id) => id !== concrete.id);
    expect(rows.map((n) => n.code.code)).toEqual(["03", "06"]);
  });

  it("collects a code and all its descendants", () => {
    expect(selfAndDescendantIds(TREE, concrete.id).size).toBe(3);
    expect(selfAndDescendantIds(TREE, framing.id)).toEqual(new Set([framing.id]));
  });
});
