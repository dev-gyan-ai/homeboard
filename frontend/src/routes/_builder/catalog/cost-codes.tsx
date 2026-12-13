import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { CostCodesPage } from "@/features/catalog/cost-codes/CostCodesPage";
import { CATALOG_AREA } from "@/features/estimates/perms";

export const Route = createFileRoute("/_builder/catalog/cost-codes")({
  component: () => (
    <RequirePermission anyOf={[...CATALOG_AREA]}>
      <CostCodesPage />
    </RequirePermission>
  ),
});
