import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { TemplatesPage } from "@/features/estimates/templates/TemplatesPage";
import { ESTIMATES_AREA } from "@/features/estimates/perms";

export const Route = createFileRoute("/_builder/estimates/templates/")({
  component: () => (
    <RequirePermission anyOf={[...ESTIMATES_AREA]}>
      <TemplatesPage />
    </RequirePermission>
  ),
});
