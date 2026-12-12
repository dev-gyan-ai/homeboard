import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { PERM } from "@/features/orgs/perms";
import { ProjectsPage } from "@/features/projects/ProjectsPage";
import { parseProjectsSearch } from "@/features/projects/search";

export const Route = createFileRoute("/_builder/projects/")({
  // S1-008: filters live in the URL; `new=true` opens the create dialog.
  validateSearch: parseProjectsSearch,
  component: () => (
    <RequirePermission anyOf={[PERM.PROJECTS_VIEW_ALL, PERM.PROJECTS_VIEW_ASSIGNED]}>
      <ProjectsPage />
    </RequirePermission>
  ),
});
