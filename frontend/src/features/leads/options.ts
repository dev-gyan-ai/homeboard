import type { components } from "@/api/schema";

/**
 * Lead option lists and their labels (S1-003 AC2). Typed against the generated API enums, so a
 * value the backend adds or drops fails typecheck. Also imported by the public lead form (S1-006).
 */

export type LeadStatus = components["schemas"]["LeadStatus"];
export type LeadSource = components["schemas"]["LeadSource"];
export type ProjectType = components["schemas"]["ProjectType"];

/** Pipeline order: the list's status filter and the S1-004 board columns. */
export const LEAD_STATUSES = [
  "new",
  "contacted",
  "estimating",
  "proposal_sent",
  "won",
  "lost",
] as const satisfies readonly LeadStatus[];

export const LEAD_STATUS_LABELS: Record<LeadStatus, string> = {
  new: "New",
  contacted: "Contacted",
  estimating: "Estimating",
  proposal_sent: "Proposal Sent",
  won: "Won",
  lost: "Lost",
};

/** Statuses counted in the open pipeline (the backend's `OPEN_STATUSES`). */
export const OPEN_LEAD_STATUSES: readonly LeadStatus[] = [
  "new",
  "contacted",
  "estimating",
  "proposal_sent",
];

export const LEAD_SOURCES = [
  "website_form",
  "referral",
  "repeat_client",
  "home_show",
  "online_ad",
  "yard_sign",
  "other",
] as const satisfies readonly LeadSource[];

export const LEAD_SOURCE_LABELS: Record<LeadSource, string> = {
  website_form: "Website form",
  referral: "Referral",
  repeat_client: "Repeat client",
  home_show: "Home show",
  online_ad: "Online ad",
  yard_sign: "Yard sign",
  other: "Other",
};

export const PROJECT_TYPES = [
  "new_build",
  "remodel",
  "addition",
  "kitchen",
  "bath",
  "roofing",
  "other",
] as const satisfies readonly ProjectType[];

export const PROJECT_TYPE_LABELS: Record<ProjectType, string> = {
  new_build: "New build",
  remodel: "Remodel",
  addition: "Addition",
  kitchen: "Kitchen",
  bath: "Bath",
  roofing: "Roofing",
  other: "Other",
};

export const LEAD_SORTS = ["created_at", "estimated_value", "projected_sale_date"] as const;
export type LeadSort = (typeof LEAD_SORTS)[number];

export const LEAD_SORT_LABELS: Record<LeadSort, string> = {
  created_at: "Date created",
  estimated_value: "Estimated value",
  projected_sale_date: "Projected sale date",
};
