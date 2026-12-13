import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { TemplateEditorPage } from "@/features/estimates/templates/TemplateEditorPage";
import { ESTIMATES_AREA } from "@/features/estimates/perms";

export const Route = createFileRoute("/_builder/estimates/templates/$templateId")({
  component: TemplateEditorPageRoute,
});

function TemplateEditorPageRoute() {
  const { templateId } = Route.useParams();
  return (
    <RequirePermission anyOf={[...ESTIMATES_AREA]}>
      <TemplateEditorPage templateId={templateId} />
    </RequirePermission>
  );
}
