import type { Estimate, EstimateSummary } from "./queries";

export const ESTIMATE_ID = "0198f0a0-0000-7000-8000-00000000e501";
export const OWNER_LEAD_ID = "0198f0a0-0000-7000-8000-00000000d001";
export const OWNER_PROJECT_ID = "0198f0a0-0000-7000-8000-00000000f001";

export function makeSummary(overrides: Partial<EstimateSummary> = {}): EstimateSummary {
  return {
    id: ESTIMATE_ID,
    chain_id: ESTIMATE_ID,
    name: "Kitchen",
    version: 1,
    status: "draft",
    grand_total: "0.00",
    line_count: 0,
    updated_at: "2026-12-12T15:00:00Z",
    ...overrides,
  };
}

export function makeEstimate(overrides: Partial<Estimate> = {}): Estimate {
  return {
    id: ESTIMATE_ID,
    chain_id: ESTIMATE_ID,
    version: 1,
    is_latest: true,
    name: "Kitchen",
    owner: { type: "lead", id: OWNER_LEAD_ID, name: "Dana kitchen", archived: false },
    origin_lead_id: null,
    status: "draft",
    global_markup_pct: "10.00",
    tax_rate_pct: "0.00",
    cost_total: "0.00",
    markup_total: "0.00",
    price_subtotal: "0.00",
    tax_total: "0.00",
    grand_total: "0.00",
    line_count: 0,
    lock_version: 3,
    editable: true,
    source_template_id: null,
    sent_at: null,
    accepted_at: null,
    superseded_at: null,
    created_at: "2026-12-12T15:00:00Z",
    created_by: null,
    updated_at: "2026-12-12T15:00:00Z",
    updated_by: null,
    ...overrides,
  };
}
