import { PlaceholderPage } from "@/components/PlaceholderPage";
import { EstimatesSubNav } from "../EstimatesSubNav";

/** Template editor page (S2-001 placeholder, replaced by S2-010). */
export function TemplateEditorPage({ templateId }: { templateId: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-4" data-template-id={templateId}>
      <EstimatesSubNav />
      <PlaceholderPage title="Template" />
    </div>
  );
}
