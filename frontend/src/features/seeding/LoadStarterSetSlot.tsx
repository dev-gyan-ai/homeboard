import { Link } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import { useAnyPermission, usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { ASK_OWNER_MESSAGE } from "./messages";

export type LoadStarterSetContext = "catalog" | "cost-codes" | "items" | "templates" | "settings";

/**
 * "Load starter set" for empty states (S2-012 AC10): the owner gets a link to the starter sets
 * page; roles that can see the catalog but not load a set get an explanation; others see nothing.
 * `context` names where it is shown (kept as a data attribute for tests and analytics hooks).
 */
export function LoadStarterSetSlot({ context = "catalog" }: { context?: LoadStarterSetContext }) {
  const canLoad = usePermission(PERM.ORG_MANAGE);
  const canSee = useAnyPermission(PERM.FINANCIALS_VIEW, PERM.CATALOG_MANAGE, PERM.ESTIMATES_MANAGE);
  if (canLoad) {
    return (
      <div className="mt-3" data-context={context}>
        <Button asChild className="min-h-11">
          <Link to="/catalog/starter-sets">Load starter set</Link>
        </Button>
      </div>
    );
  }
  if (canSee) {
    return (
      <p className="mt-3 text-sm text-muted-foreground" data-context={context}>
        {ASK_OWNER_MESSAGE}
      </p>
    );
  }
  return null;
}
