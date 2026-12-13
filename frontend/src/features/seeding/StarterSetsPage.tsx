import { PlaceholderPage } from "@/components/PlaceholderPage";
import { CatalogSubNav } from "@/features/catalog/CatalogSubNav";

/** Starter sets page (S2-001 placeholder, replaced by S2-012). */
export function StarterSetsPage() {
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <CatalogSubNav />
      <PlaceholderPage title="Starter sets" />
    </div>
  );
}
