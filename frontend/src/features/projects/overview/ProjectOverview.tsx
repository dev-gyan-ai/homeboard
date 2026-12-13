import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useProject } from "../api";
import { ProjectPeopleSection } from "../people/ProjectPeopleSection";
import { type ProjectTimeline, useProjectOverview } from "./api";
import { ContractCard } from "./ContractCard";
import { FilesCard } from "./FilesCard";
import { OverviewHeader } from "./OverviewHeader";
import { PlaceholderCards } from "./PlaceholderCards";

/**
 * The job dashboard (S1-010): one column below `md`, two above. A 404 is shown by the frame
 * header, so this renders nothing for it.
 */
export function ProjectOverview({ projectId }: { projectId: string }) {
  const overview = useProjectOverview(projectId);
  const detail = useProject(projectId);

  if (overview.isPending) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true">
        <Skeleton className="h-6 w-32" />
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-24 w-full" />
      </div>
    );
  }
  if (overview.isError) {
    if (detail.isError) return null; // the frame header explains (404 and the like)
    return (
      <Alert variant="destructive">
        <AlertDescription className="flex flex-wrap items-center gap-2">
          <span>We couldn&apos;t load the dashboard.</span>
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              void overview.refetch();
            }}
          >
            Try again
          </Button>
        </AlertDescription>
      </Alert>
    );
  }

  const data = overview.data;
  // The detail query is updated the moment a status changes; the overview refetches after it.
  const project = detail.data ?? data.project;
  // Closing is known at once from the detail copy; do not wait for the overview refetch.
  const timeline: ProjectTimeline =
    project.status === "closed"
      ? {
          ...data.timeline,
          state: "closed",
          days_until_start: null,
          days_remaining: null,
          overdue_days: null,
        }
      : data.timeline;
  return (
    <section aria-label="Job dashboard" className="flex flex-col gap-4">
      <h2 className="text-xl font-semibold">Overview</h2>
      <OverviewHeader project={project} overview={{ ...data, timeline }} />
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <ContractCard project={data.project} />
        <FilesCard projectId={projectId} />
        <PlaceholderCards />
      </div>
      <ProjectPeopleSection projectId={projectId} />
    </section>
  );
}
