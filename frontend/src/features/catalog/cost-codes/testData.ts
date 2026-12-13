import type { CostCode } from "./queries";

export const COST_CODES = "GET /api/v1/catalog/cost-codes";
export const CREATE_COST_CODE = "POST /api/v1/catalog/cost-codes";

export function makeCode(overrides: Partial<CostCode> & { id: string }): CostCode {
  return {
    code: "03",
    name: "Concrete",
    parent_id: null,
    depth: 1,
    archived: false,
    has_active_children: false,
    created_at: "2026-12-13T10:00:00Z",
    updated_at: "2026-12-13T10:00:00Z",
    ...overrides,
  };
}

export const concrete = makeCode({
  id: "0198f0a0-0000-7000-8000-00000000c001",
  has_active_children: true,
});
export const footings = makeCode({
  id: "0198f0a0-0000-7000-8000-00000000c002",
  code: "03-100",
  name: "Footings",
  parent_id: concrete.id,
  depth: 2,
});
export const slabs = makeCode({
  id: "0198f0a0-0000-7000-8000-00000000c003",
  code: "03-200",
  name: "Slabs",
  parent_id: concrete.id,
  depth: 2,
});
export const framing = makeCode({
  id: "0198f0a0-0000-7000-8000-00000000c004",
  code: "06",
  name: "Framing",
});
export const TREE = [concrete, footings, slabs, framing];
