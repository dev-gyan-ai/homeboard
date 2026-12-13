import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useRouteContext } from "@tanstack/react-router";
import { ApiError } from "@/api/errors";
import { EmptyState } from "@/components/EmptyState";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { ArchiveEstimateButton } from "../header/ArchiveEstimateButton";
import { EstimateHeaderForm } from "../header/EstimateHeaderForm";
import { EstimateStatusChip } from "../header/EstimateStatusChip";
import { estimateQuery, type Estimate } from "../header/queries";
import { CatalogPickerSlot } from "./slots/CatalogPickerSlot";
import { TemplateActionsSlot } from "./slots/TemplateActionsSlot";
import { VersionBarSlot } from "./slots/VersionBarSlot";
import { LineOptionsSlot } from "../sheet/slots/LineOptionsSlot";
import { TaxSettingsSlot } from "../sheet/slots/TaxSettingsSlot";
import { TotalsExtrasSlot } from "../sheet/slots/TotalsExtrasSlot";

const linkClass =
  "flex min-h-11 w-fit items-center text-sm font-medium text-muted-foreground hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none";

function OwnerLink({ estimate }: { estimate: Estimate }) {
  const { owner } = estimate;
  return owner.type === "lead" ? (
    <Link to="/leads/$leadId" params={{ leadId: owner.id }} className={linkClass}>
      {`Lead: ${owner.name}`}
    </Link>
  ) : (
    <Link to="/projects/$projectId/estimate" params={{ projectId: owner.id }} className={linkClass}>
      {`Project: ${owner.name}`}
    </Link>
  );
}

/**
 * The estimate editor frame (S2-001 AC7) with the header area filled by S2-005: back link,
 * heading, owner link, status, the header form and Archive. S2-006 takes over the body; the slot
 * owners replace their own slot files only.
 */
export function EstimateEditorPage({ estimateId }: { estimateId: string }) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const canManage = usePermission(PERM.ESTIMATES_MANAGE);
  const navigate = useNavigate();
  const query = useQuery(estimateQuery(orgId, estimateId));
  const estimate = query.data;

  let header;
  if (query.isPending) {
    header = (
      <div role="status" aria-label="Loading estimate" className="flex flex-col gap-3">
        <Skeleton className="h-8 w-1/2" />
        <Skeleton className="h-24 w-full" />
      </div>
    );
  } else if (!estimate) {
    const notFound = query.error instanceof ApiError && query.error.status === 404;
    header = (
      <EmptyState
        title={notFound ? "Estimate not found" : "We couldn't load this estimate"}
        action={
          notFound ? null : (
            <Button type="button" className="min-h-11" onClick={() => void query.refetch()}>
              Try again
            </Button>
          )
        }
      >
        {notFound ? "It may have been archived or you may not have access." : null}
      </EmptyState>
    );
  } else {
    const ownerHome =
      estimate.owner.type === "lead"
        ? () => navigate({ to: "/leads/$leadId", params: { leadId: estimate.owner.id } })
        : () =>
            navigate({
              to: "/projects/$projectId/estimate",
              params: { projectId: estimate.owner.id },
            });
    header = (
      <>
        <div className="flex min-w-0 flex-col gap-1">
          <h1 className="text-2xl font-semibold [overflow-wrap:anywhere]">{estimate.name}</h1>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <OwnerLink estimate={estimate} />
            <span className="text-sm text-muted-foreground">{`v${String(estimate.version)}`}</span>
            <EstimateStatusChip status={estimate.status} />
          </div>
        </div>
        <EstimateHeaderForm estimate={estimate} />
        {canManage && estimate.editable && estimate.version === 1 ? (
          <ArchiveEstimateButton
            estimateId={estimate.id}
            name={estimate.name}
            onArchived={() => void ownerHome()}
          />
        ) : null}
      </>
    );
  }

  return (
    <div className="flex min-w-0 flex-col gap-4" data-estimate-id={estimateId}>
      <Link to="/estimates" className={linkClass}>
        Back to estimates
      </Link>
      {header}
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
