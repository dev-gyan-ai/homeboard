import { PlaceholderPage } from "@/components/PlaceholderPage";
import { EstimatesSubNav } from "../EstimatesSubNav";

/** Templates page (S2-001 placeholder, replaced by S2-010). */
export function TemplatesPage() {
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <EstimatesSubNav />
      <PlaceholderPage title="Templates" />
    </div>
  );
}
