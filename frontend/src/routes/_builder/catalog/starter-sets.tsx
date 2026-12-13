import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { StarterSetsPage } from "@/features/seeding/StarterSetsPage";
import { CATALOG_AREA } from "@/features/estimates/perms";

export const Route = createFileRoute("/_builder/catalog/starter-sets")({
  component: () => (
    <RequirePermission anyOf={[...CATALOG_AREA]}>
      <StarterSetsPage />
    </RequirePermission>
  ),
});
