import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { EstimateEditorPage } from "@/features/estimates/editor/EstimateEditorPage";
import { ESTIMATES_AREA } from "@/features/estimates/perms";

export const Route = createFileRoute("/_builder/estimates/$estimateId")({
  component: EstimateEditorPageRoute,
});

function EstimateEditorPageRoute() {
  const { estimateId } = Route.useParams();
  return (
    <RequirePermission anyOf={[...ESTIMATES_AREA]}>
      <EstimateEditorPage estimateId={estimateId} />
    </RequirePermission>
  );
}
