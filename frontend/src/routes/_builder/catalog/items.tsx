import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { ItemsPage } from "@/features/catalog/items/ItemsPage";
import { CATALOG_AREA } from "@/features/estimates/perms";

export const Route = createFileRoute("/_builder/catalog/items")({
  component: () => (
    <RequirePermission anyOf={[...CATALOG_AREA]}>
      <ItemsPage />
    </RequirePermission>
  ),
});
