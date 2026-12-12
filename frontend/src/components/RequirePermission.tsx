import type { ReactNode } from "react";
import { NotAllowedPage } from "@/components/NotAllowedPage";
import { useAnyPermission } from "@/features/orgs/hooks";
import type { Perm } from "@/features/orgs/perms";

/**
 * Renders `children` only if the role holds at least one of `anyOf`; otherwise the standard
 * "not allowed" screen (S1-001 AC2). A UI convenience: every endpoint enforces it too.
 */
export function RequirePermission({
  anyOf,
  children,
}: {
  anyOf: readonly [Perm, ...Perm[]];
  children: ReactNode;
}) {
  const allowed = useAnyPermission(...anyOf);
  return allowed ? children : <NotAllowedPage />;
}
