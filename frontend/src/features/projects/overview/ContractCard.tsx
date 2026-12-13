import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { formatMoney } from "@/lib/money";
import { contractValueOf, type Project } from "../options";

/**
 * The contract value (AC2). Shown only when the API sent it and the user holds
 * `financials.view`: the server omission is the real guard, this check is cosmetic.
 */
export function ContractCard({ project }: { project: Project }) {
  const canView = usePermission(PERM.FINANCIALS_VIEW);
  const money = contractValueOf(project);
  if (!canView || !money.visible) return null;
  return (
    <Card aria-label="Contract">
      <CardHeader>
        <CardTitle className="text-base">Contract</CardTitle>
      </CardHeader>
      <CardContent className="text-2xl font-semibold">
        {money.value !== null ? (
          formatMoney(money.value)
        ) : (
          <span className="text-base font-normal text-muted-foreground">Not set</span>
        )}
      </CardContent>
    </Card>
  );
}
