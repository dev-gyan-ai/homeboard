import type { EstimateListItem, EstimateListPage } from "./queries";

export const LIST = "GET /api/v1/estimates";

export function makeListItem(overrides: Partial<EstimateListItem> = {}): EstimateListItem {
  return {
    id: "0198f0a0-0000-7000-8000-00000000e501",
    chain_id: "0198f0a0-0000-7000-8000-00000000e501",
    name: "Kitchen",
    version: 1,
    status: "draft",
    owner: {
      type: "lead",
      id: "0198f0a0-0000-7000-8000-00000000d001",
      name: "Dana kitchen",
      archived: false,
    },
    grand_total: "1000.00",
    updated_at: "2026-12-12T15:00:00Z",
    ...overrides,
  };
}

export function makeListPage(
  items: EstimateListItem[],
  overrides: Partial<EstimateListPage> = {},
): EstimateListPage {
  return {
    items,
    next_cursor: null,
    total_count: items.length,
    accepted_total: "0.00",
    ...overrides,
  };
}
