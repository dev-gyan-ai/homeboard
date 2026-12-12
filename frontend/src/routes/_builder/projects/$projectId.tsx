import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { PERM } from "@/features/orgs/perms";
import { ProjectFrame } from "@/features/projects/frame/ProjectFrame";

export const Route = createFileRoute("/_builder/projects/$projectId")({
  component: ProjectFrameRoute,
});

function ProjectFrameRoute() {
  const { projectId } = Route.useParams();
  return (
    <RequirePermission anyOf={[PERM.PROJECTS_VIEW_ALL, PERM.PROJECTS_VIEW_ASSIGNED]}>
      <ProjectFrame projectId={projectId} />
    </RequirePermission>
  );
}
