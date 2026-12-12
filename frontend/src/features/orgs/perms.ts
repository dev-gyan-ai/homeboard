import type { Permission } from "./permissions";

/**
 * Named permission values, mirroring `backend/app/core/permissions.Perm` (S1-001). Use these in
 * UI code (`PERM.LEADS_MANAGE`) instead of string literals. Hiding UI is a convenience: the
 * server enforces every permission.
 */
export const PERM = {
  APP_ACCESS: "app.access",
  ORG_MANAGE: "org.manage",
  MEMBERS_MANAGE: "members.manage",
  BILLING_MANAGE: "billing.manage",
  AUDIT_VIEW: "audit.view",
  PROJECTS_VIEW_ALL: "projects.view_all",
  PROJECTS_VIEW_ASSIGNED: "projects.view_assigned",
  PROJECTS_MANAGE: "projects.manage",
  LEADS_MANAGE: "leads.manage",
  ESTIMATES_MANAGE: "estimates.manage",
  PROPOSALS_MANAGE: "proposals.manage",
  CHANGE_ORDERS_MANAGE: "change_orders.manage",
  CONTACTS_MANAGE: "contacts.manage",
  CATALOG_MANAGE: "catalog.manage",
  FINANCIALS_MANAGE: "financials.manage",
  PAYMENTS_MANAGE: "payments.manage",
  FINANCIALS_VIEW: "financials.view",
  INVOICES_MANAGE: "invoices.manage",
  SCHEDULE_VIEW: "schedule.view",
  SCHEDULE_EDIT: "schedule.edit",
  TASKS_MANAGE: "tasks.manage",
  DAILY_LOGS_MANAGE: "daily_logs.manage",
  FILES_MANAGE: "files.manage",
  PORTAL_CLIENT: "portal.client",
  PORTAL_SUB: "portal.sub",
} as const satisfies Record<string, Permission>;

export type Perm = Permission;

/**
 * True when `held` contains at least one of `anyOf`. `null` means "any builder user" (no extra
 * permission needed). An empty `anyOf` list allows nobody.
 */
export function hasAnyPermission(
  held: readonly string[] | undefined,
  anyOf: readonly Perm[] | null,
): boolean {
  if (anyOf === null) return true;
  if (!held) return false;
  return anyOf.some((perm) => held.includes(perm));
}
