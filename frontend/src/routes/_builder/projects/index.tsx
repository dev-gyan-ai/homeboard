import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { PERM } from "@/features/orgs/perms";
import { ProjectsPage } from "@/features/projects/ProjectsPage";

export const Route = createFileRoute("/_builder/projects/")({
  component: () => (
    <RequirePermission anyOf={[PERM.PROJECTS_VIEW_ALL, PERM.PROJECTS_VIEW_ASSIGNED]}>
      <ProjectsPage />
    </RequirePermission>
  ),
});
