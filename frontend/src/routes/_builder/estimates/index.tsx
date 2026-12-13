import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { EstimatesListPage } from "@/features/estimates/list/EstimatesListPage";
import { ESTIMATES_AREA } from "@/features/estimates/perms";

export const Route = createFileRoute("/_builder/estimates/")({
  component: () => (
    <RequirePermission anyOf={[...ESTIMATES_AREA]}>
      <EstimatesListPage />
    </RequirePermission>
  ),
});
