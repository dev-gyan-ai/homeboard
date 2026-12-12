import { Link } from "@tanstack/react-router";
import { ApiError } from "@/api/errors";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useProject } from "../api";
import { ProjectStatusBadge } from "../ProjectStatusBadge";

/**
 * The project's title area (S1-008): name, number and status. A project the user can't see
 * (missing, archived, another company or not assigned) is a 404: "Project not found".
 */
export function ProjectFrameHeader({ projectId }: { projectId: string }) {
  const project = useProject(projectId);

  if (project.isPending) {
    return (
      <div className="flex min-w-0 flex-col gap-2" aria-busy="true">
        <h1 className="sr-only">Loading project</h1>
        <Skeleton className="h-8 w-48 max-w-full" />
        <Skeleton className="h-5 w-32 max-w-full" />
      </div>
    );
  }

  if (project.isError) {
    if (project.error instanceof ApiError && project.error.status === 404) {
      return (
        <div className="flex min-w-0 flex-col gap-2">
          <h1 className="text-2xl font-semibold">Project not found</h1>
          <p className="text-muted-foreground">
            It may have been archived, or you may not be on its team.
          </p>
          <Link
            to="/projects"
            className="inline-flex min-h-11 items-center self-start font-medium text-primary underline-offset-4 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
          >
            Back to projects
          </Link>
        </div>
      );
    }
    return (
      <div className="flex min-w-0 flex-col gap-2">
        <h1 className="text-2xl font-semibold">Project</h1>
        <Alert variant="destructive">
          <AlertDescription className="flex flex-wrap items-center gap-2">
            <span>We couldn&apos;t load this project.</span>
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                void project.refetch();
              }}
            >
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      </div>
    );
  }

  const { data } = project;
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <h1 className="min-w-0 text-2xl font-semibold [overflow-wrap:anywhere]">{data.name}</h1>
      <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
        <span>{data.number}</span>
        <ProjectStatusBadge status={data.status} />
      </div>
    </div>
  );
}
