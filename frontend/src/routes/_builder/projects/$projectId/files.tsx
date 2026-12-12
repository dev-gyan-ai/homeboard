import { createFileRoute } from "@tanstack/react-router";
import { FilesTab } from "@/features/files/FilesTab";
import { validateFilesSearch } from "@/features/files/filesSearch";

export const Route = createFileRoute("/_builder/projects/$projectId/files")({
  validateSearch: validateFilesSearch,
  component: FilesTabRoute,
});

function FilesTabRoute() {
  const { projectId } = Route.useParams();
  return <FilesTab projectId={projectId} />;
}
