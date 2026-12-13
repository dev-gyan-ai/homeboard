import type { CatalogItem } from "./queries";

export const ITEMS = "GET /api/v1/catalog/items";
export const CREATE_ITEM = "POST /api/v1/catalog/items";

export function makeItem(overrides: Partial<CatalogItem> & { id: string }): CatalogItem {
  return {
    name: "Concrete mix",
    cost_code: {
      id: "0198f0a0-0000-7000-8000-00000000c001",
      code: "03",
      name: "Concrete",
      parent_id: null,
      archived: false,
    },
    cost_type: "material",
    unit: "CY",
    unit_cost: "1000.5",
    default_markup_pct: "12.50",
    archived: false,
    created_at: "2026-12-13T10:00:00Z",
    updated_at: "2026-12-13T10:00:00Z",
    ...overrides,
  };
}

export function page(items: CatalogItem[], next: string | null = null) {
  return { items, next_cursor: next, total_count: items.length };
}

export const mix = makeItem({ id: "i-1" });
export const labor = makeItem({
  id: "i-2",
  name: "Framing crew",
  cost_type: "labor",
  unit: "hr",
  unit_cost: "55.00",
  default_markup_pct: null,
});
