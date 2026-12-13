import { PlaceholderPage } from "@/components/PlaceholderPage";
import { CatalogSubNav } from "../CatalogSubNav";

/** Items page (S2-001 placeholder, replaced by S2-004). */
export function ItemsPage() {
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <CatalogSubNav />
      <PlaceholderPage title="Items" />
    </div>
  );
}
