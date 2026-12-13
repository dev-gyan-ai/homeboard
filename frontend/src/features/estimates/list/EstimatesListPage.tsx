import { PlaceholderPage } from "@/components/PlaceholderPage";
import { EstimatesSubNav } from "../EstimatesSubNav";

/** Estimates page (S2-001 placeholder, replaced by S2-013). */
export function EstimatesListPage() {
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <EstimatesSubNav />
      <PlaceholderPage title="Estimates" />
    </div>
  );
}
