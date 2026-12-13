import { Link } from "@tanstack/react-router";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { cn } from "@/lib/utils";
import { useGettingStarted } from "./queries";

const actionClass = cn(buttonVariants({ variant: "outline" }), "min-h-11");

/** The new-organization prompt (S1-014 AC5): up to three actions, each shown only if the user
 * may use the screen it opens. */
export function GettingStartedCard() {
  const canLeads = usePermission(PERM.LEADS_MANAGE);
  const canProjects = usePermission(PERM.PROJECTS_MANAGE);
  const canFiles = usePermission(PERM.FILES_MANAGE);
  const canViewAll = usePermission(PERM.PROJECTS_VIEW_ALL);
  const canViewAssigned = usePermission(PERM.PROJECTS_VIEW_ASSIGNED);
  const canViewProjects = canViewAll || canViewAssigned;
  const query = useGettingStarted(true);
  if (!query.data?.show) return null;
  const canUpload = canFiles && canViewProjects;
  if (!canLeads && !canProjects && !canUpload) return null;
  return (
    <Card data-testid="card-getting-started">
      <CardHeader>
        <CardTitle>Get started</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <p>Your company is set up. Here is how to get going.</p>
        <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
          {canLeads ? (
            <Link to="/leads/new" className={actionClass}>
              Add a lead
            </Link>
          ) : null}
          {canProjects ? (
            <Link to="/projects" search={{ new: true }} className={actionClass}>
              Create a project
            </Link>
          ) : null}
          {canUpload ? (
            <Link to="/projects" className={actionClass}>
              Upload plans
            </Link>
          ) : null}
        </div>
        {canUpload ? (
          <p className="text-sm text-muted-foreground">
            Create a project, then upload plans to its Files tab.
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}
