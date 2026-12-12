import type { components } from "@/api/schema";

export type Role = components["schemas"]["Role"];

const ROLE_LABELS: Record<Role, string> = {
  owner: "Owner",
  project_manager: "Project Manager",
  field: "Field",
  office: "Office",
  client: "Client",
  sub: "Sub",
};

export function roleLabel(role: Role): string {
  return ROLE_LABELS[role];
}

/**
 * The permission catalogue from `backend/app/core/permissions.py` (S0-007 AC3). The API returns
 * permissions as plain strings; this list only lets UI code name them without typos.
 * Hiding a button is a convenience: the server enforces every permission.
 */
export type Permission =
  | "app.access"
  | "org.manage"
  | "members.manage"
  | "billing.manage"
  | "audit.view"
  | "projects.view_all"
  | "projects.view_assigned"
  | "projects.manage"
  | "leads.manage"
  | "estimates.manage"
  | "proposals.manage"
  | "change_orders.manage"
  | "contacts.manage"
  | "catalog.manage"
  | "financials.manage"
  | "payments.manage"
  | "financials.view"
  | "invoices.manage"
  | "schedule.view"
  | "schedule.edit"
  | "tasks.manage"
  | "daily_logs.manage"
  | "files.manage"
  | "portal.client"
  | "portal.sub";
