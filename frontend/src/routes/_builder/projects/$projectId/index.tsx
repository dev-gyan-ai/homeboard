import { createFileRoute } from "@tanstack/react-router";
import { ProjectOverview } from "@/features/projects/overview/ProjectOverview";

export const Route = createFileRoute("/_builder/projects/$projectId/")({
  component: ProjectOverviewRoute,
});

function ProjectOverviewRoute() {
  const { projectId } = Route.useParams();
  return <ProjectOverview projectId={projectId} />;
}
