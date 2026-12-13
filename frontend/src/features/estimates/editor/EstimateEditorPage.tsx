import { Link } from "@tanstack/react-router";
import { EmptyState } from "@/components/EmptyState";
import { CatalogPickerSlot } from "./slots/CatalogPickerSlot";
import { TemplateActionsSlot } from "./slots/TemplateActionsSlot";
import { VersionBarSlot } from "./slots/VersionBarSlot";
import { LineOptionsSlot } from "../sheet/slots/LineOptionsSlot";
import { TaxSettingsSlot } from "../sheet/slots/TaxSettingsSlot";
import { TotalsExtrasSlot } from "../sheet/slots/TotalsExtrasSlot";

/**
 * The estimate editor frame (S2-001 AC7): back link, heading, a body area and a totals area
 * (a sticky bottom bar below `md`), with the named slots rendered in place. S2-005 and S2-006
 * fill the frame; the slot owners replace their own slot files only.
 */
export function EstimateEditorPage({ estimateId }: { estimateId: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-4" data-estimate-id={estimateId}>
      <Link
        to="/estimates"
        className="flex min-h-11 w-fit items-center text-sm font-medium text-muted-foreground hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
      >
        Back to estimates
      </Link>
      <h1 className="text-2xl font-semibold">Estimate</h1>
      <VersionBarSlot estimateId={estimateId} />
      <TemplateActionsSlot estimateId={estimateId} />
      <div className="min-w-0" data-testid="estimate-body">
        <EmptyState title="Coming soon in this sprint">
          We&apos;re building this now. Check back soon.
        </EmptyState>
        <CatalogPickerSlot estimateId={estimateId} />
        <LineOptionsSlot estimateId={estimateId} />
      </div>
      <aside
        aria-label="Estimate totals"
        className="sticky bottom-0 min-w-0 border-t bg-background py-3 md:static md:border-t-0"
      >
        <TaxSettingsSlot estimateId={estimateId} />
        <TotalsExtrasSlot estimateId={estimateId} />
      </aside>
    </div>
  );
}
