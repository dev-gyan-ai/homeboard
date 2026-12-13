import { PlaceholderPage } from "@/components/PlaceholderPage";
import { CatalogSubNav } from "../CatalogSubNav";

/** Cost codes page (S2-001 placeholder, replaced by S2-002). */
export function CostCodesPage() {
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <CatalogSubNav />
      <PlaceholderPage title="Cost codes" />
    </div>
  );
}
