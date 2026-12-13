import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { ProjectEstimatesTab } from "@/features/estimates/owner/ProjectEstimatesTab";
import { ESTIMATES_AREA } from "@/features/estimates/perms";

export const Route = createFileRoute("/_builder/projects/$projectId/estimate")({
  component: ProjectEstimatesTabRoute,
});

function ProjectEstimatesTabRoute() {
  const { projectId } = Route.useParams();
  return (
    <RequirePermission anyOf={[...ESTIMATES_AREA]}>
      <ProjectEstimatesTab projectId={projectId} />
    </RequirePermission>
  );
}
