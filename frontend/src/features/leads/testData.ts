import type { TeamMember } from "@/features/team/useTeamMembers";
import { testMe } from "@/test/render";
import type { Lead, LeadContact, LeadListItem, LeadPage } from "./queries";

export const LEADS = "GET /api/v1/leads";
export const CREATE_LEAD = "POST /api/v1/leads";
export const TEAM = "GET /api/v1/organizations/current/members";

export const LEAD_ID = "0198f0a0-0000-7000-8000-00000000d001";
export const leadPath = (id = LEAD_ID) => `/api/v1/leads/${id}`;

export const me = { id: testMe.user.id, display_name: testMe.user.name };
export const sam = { id: "0198f0a0-0000-7000-8000-000000000002", display_name: "Sam Seller" };

export const team: TeamMember[] = [
  {
    id: "0198f0a0-0000-7000-8000-0000000000e1",
    user_id: me.id,
    name: me.display_name,
    role: "owner",
  },
  {
    id: "0198f0a0-0000-7000-8000-0000000000e2",
    user_id: sam.id,
    name: sam.display_name,
    role: "project_manager",
  },
];

export function makeLeadContact(overrides: Partial<LeadContact> = {}): LeadContact {
  return {
    contact_id: "0198f0a0-0000-7000-8000-00000000c001",
    display_name: "Dana Homeowner",
    type: "client",
    email: "dana@example.com",
    phone: "(555) 010-2000",
    is_primary: true,
    archived: false,
    ...overrides,
  };
}

export function makeLeadItem(overrides: Partial<LeadListItem> = {}): LeadListItem {
  return {
    id: LEAD_ID,
    title: "Dana kitchen",
    status: "new",
    source: "referral",
    project_type: "kitchen",
    address: "12 Oak St",
    estimated_value: "25000.50",
    confidence: 60,
    projected_sale_date: "2027-03-15",
    salesperson: me,
    primary_contact: makeLeadContact(),
    is_unseen: false,
    possible_spam: false,
    created_at: "2026-12-01T15:00:00Z",
    ...overrides,
  };
}

export function makeLead(overrides: Partial<Lead> = {}): Lead {
  return {
    id: LEAD_ID,
    title: "Dana kitchen",
    status: "new",
    source: "referral",
    project_type: "kitchen",
    address: "12 Oak St",
    estimated_value: "25000.50",
    confidence: 60,
    projected_sale_date: "2027-03-15",
    salesperson: me,
    notes: "Wants an island.",
    lost_reason: null,
    origin: "user",
    is_unseen: false,
    possible_spam: false,
    contacts: [makeLeadContact()],
    created_at: "2026-12-01T15:00:00Z",
    created_by: me,
    updated_at: "2026-12-02T16:30:00Z",
    updated_by: sam,
    ...overrides,
  };
}

export function leadPage(
  items: LeadListItem[],
  extra: Partial<Omit<LeadPage, "items">> = {},
): LeadPage {
  return {
    items,
    next_cursor: null,
    total_count: items.length,
    estimated_value_total: "0.00",
    open_estimated_value_total: "0.00",
    ...extra,
  };
}
