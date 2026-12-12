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
  return { id: org.id, name: org.name, role, permissions };
}
