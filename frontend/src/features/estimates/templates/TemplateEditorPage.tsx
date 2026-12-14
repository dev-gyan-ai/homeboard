import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useRouteContext } from "@tanstack/react-router";
import { ApiError } from "@/api/errors";
import { EmptyState } from "@/components/EmptyState";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { EstimatesSubNav } from "../EstimatesSubNav";
import { SheetEditor } from "../sheet/SheetEditor";
import { ArchiveTemplateButton } from "./ArchiveTemplateButton";
import { templateSheetQuery } from "./queries";
import { TemplateHeaderForm } from "./TemplateHeaderForm";
import { toTemplateSheetView } from "./types";
import { useTemplateSheetActions } from "./useTemplateSheetActions";

const linkClass =
  "flex min-h-11 w-fit items-center text-sm font-medium text-muted-foreground hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none";

/**
 * A template's groups and lines in the estimate sheet layout (S2-010 AC5). A template has no
 * status or version; Office (and anyone without `estimates.manage`) sees it read-only.
 */
export function TemplateEditorPage({ templateId }: { templateId: string }) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const navigate = useNavigate();
  const query = useQuery(templateSheetQuery(orgId, templateId));
  const actions = useTemplateSheetActions(templateId);
  const sheet = query.data;

  let body;
  if (query.isPending) {
    body = (
      <div role="status" aria-label="Loading template" className="flex flex-col gap-3">
        <Skeleton className="h-8 w-1/2" />
        <Skeleton className="h-24 w-full" />
      </div>
    );
  } else if (!sheet) {
    const notFound = query.error instanceof ApiError && query.error.status === 404;
    body = (
      <EmptyState
        title={notFound ? "Template not found" : "We couldn't load this template"}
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
    const { template } = sheet;
    body = (
      <>
        <h1 className="text-2xl font-semibold [overflow-wrap:anywhere]">{template.name}</h1>
        {template.editable ? null : (
          <Alert>
            <AlertDescription>You can view this template but not change it.</AlertDescription>
          </Alert>
        )}
        <TemplateHeaderForm template={template} />
        {template.editable ? (
          <div>
            <ArchiveTemplateButton
              templateId={template.id}
              name={template.name}
              onArchived={() => void navigate({ to: "/estimates/templates" })}
            />
          </div>
        ) : null}
        <SheetEditor
          view={toTemplateSheetView(sheet)}
          editable={template.editable}
          actions={actions}
        />
      </>
    );
  }

  return (
    <div className="flex min-w-0 flex-col gap-4" data-template-id={templateId}>
      <EstimatesSubNav />
      <Link to="/estimates/templates" className={linkClass}>
        Back to templates
      </Link>
      {body}
    </div>
  );
}
