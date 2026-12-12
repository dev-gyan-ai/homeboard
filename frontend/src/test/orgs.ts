import type { Me } from "@/features/auth/meQuery";
import type { Role } from "@/features/orgs/permissions";
import type { CurrentOrg, Membership } from "@/features/orgs/queries";
import { testMe } from "./render";

export const orgA = {
  id: "0198f0a0-0000-7000-8000-0000000000aa",
  name: "Acme Remodeling",
} as const;
export const orgB = {
  id: "0198f0a0-0000-7000-8000-0000000000bb",
  name: "Birch Homes",
} as const;

export function membership(org: { id: string; name: string }, role: Role = "owner"): Membership {
  return { organization_id: org.id, organization_name: org.name, role };
}

export function meWith(memberships: Membership[], defaultOrgId: string | null = null): Me {
  return { ...testMe, memberships, default_organization_id: defaultOrgId };
}

export function currentOrg(
  org: { id: string; name: string },
  role: Role = "owner",
  permissions: string[] = ["app.access"],
): CurrentOrg {
  return { id: org.id, name: org.name, role, permissions, timezone: "America/New_York" };
}

/**
 * Default permissions per builder role, mirroring `DEFAULT_ROLE_PERMISSIONS` in
 * `backend/app/core/permissions.py` (S0-007).
 */
export const ROLE_PERMISSIONS = {
  owner: [
    "app.access",
    "org.manage",
    "members.manage",
    "billing.manage",
    "audit.view",
    "projects.view_all",
    "projects.view_assigned",
    "projects.manage",
    "leads.manage",
    "estimates.manage",
    "proposals.manage",
    "change_orders.manage",
    "contacts.manage",
    "catalog.manage",
    "financials.manage",
    "payments.manage",
    "financials.view",
    "invoices.manage",
    "schedule.view",
    "schedule.edit",
    "tasks.manage",
    "daily_logs.manage",
    "files.manage",
  ],
  project_manager: [
    "app.access",
    "projects.view_all",
    "projects.view_assigned",
    "projects.manage",
    "leads.manage",
    "estimates.manage",
    "proposals.manage",
    "change_orders.manage",
    "contacts.manage",
    "financials.view",
    "invoices.manage",
    "schedule.view",
    "schedule.edit",
    "tasks.manage",
    "daily_logs.manage",
    "files.manage",
  ],
  field: [
    "app.access",
    "projects.view_assigned",
    "schedule.view",
    "schedule.edit",
    "tasks.manage",
    "daily_logs.manage",
    "files.manage",
  ],
  office: [
    "app.access",
    "projects.view_all",
    "projects.view_assigned",
    "contacts.manage",
    "catalog.manage",
    "financials.manage",
    "payments.manage",
    "financials.view",
    "invoices.manage",
    "schedule.view",
    "files.manage",
  ],
} as const satisfies Record<Exclude<Role, "client" | "sub">, readonly string[]>;

export type BuilderRole = keyof typeof ROLE_PERMISSIONS;

/** renderRoute options for a signed-in user with `role`'s default permissions in orgA. */
export function signedInAs(role: BuilderRole, timezone = "America/New_York") {
  return {
    me: meWith([membership(orgA, role)], orgA.id),
    currentOrgs: [{ ...currentOrg(orgA, role, [...ROLE_PERMISSIONS[role]]), timezone }],
  };
}
