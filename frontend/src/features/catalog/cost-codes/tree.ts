import type { CostCode } from "./queries";

export type TreeNode = { code: CostCode; children: TreeNode[] };

/** Builds the tree from the flat pre-order list. A code whose parent is missing becomes a root. */
export function buildTree(flat: readonly CostCode[]): TreeNode[] {
  const nodes = new Map<string, TreeNode>();
  for (const code of flat) nodes.set(code.id, { code, children: [] });
  const roots: TreeNode[] = [];
  for (const code of flat) {
    const node = nodes.get(code.id) as TreeNode;
    const parent = code.parent_id ? nodes.get(code.parent_id) : undefined;
    if (parent) parent.children.push(node);
    else roots.push(node);
  }
  return roots;
}

function matches(code: CostCode, q: string): boolean {
  return code.code.toLowerCase().includes(q) || code.name.toLowerCase().includes(q);
}

/**
 * Keeps nodes that match `query` (code or name, case-insensitive) and the ancestors of matches.
 * `expand` holds the ids of kept ancestors, which a search opens automatically.
 */
export function filterTree(
  nodes: readonly TreeNode[],
  query: string,
): { nodes: TreeNode[]; expand: Set<string> } {
  const q = query.trim().toLowerCase();
  const expand = new Set<string>();
  if (q === "") return { nodes: [...nodes], expand };
  function walk(list: readonly TreeNode[]): TreeNode[] {
    const kept: TreeNode[] = [];
    for (const node of list) {
      const children = walk(node.children);
      if (children.length > 0) {
        expand.add(node.code.id);
        kept.push({ code: node.code, children });
      } else if (matches(node.code, q)) {
        kept.push({ code: node.code, children: [] });
      }
    }
    return kept;
  }
  return { nodes: walk(nodes), expand };
}

/** The visible rows in order; children show only while their parent is expanded. */
export function visibleRows(
  nodes: readonly TreeNode[],
  isExpanded: (id: string) => boolean,
): TreeNode[] {
  const rows: TreeNode[] = [];
  function walk(list: readonly TreeNode[]) {
    for (const node of list) {
      rows.push(node);
      if (node.children.length > 0 && isExpanded(node.code.id)) walk(node.children);
    }
  }
  walk(nodes);
  return rows;
}

/** The id of a code and all of its descendants (what a code can't be moved under). */
export function selfAndDescendantIds(flat: readonly CostCode[], id: string): Set<string> {
  const ids = new Set<string>([id]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const code of flat) {
      if (code.parent_id && ids.has(code.parent_id) && !ids.has(code.id)) {
        ids.add(code.id);
        grew = true;
      }
    }
  }
  return ids;
}
