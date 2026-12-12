import { createFileRoute } from "@tanstack/react-router";
import { FilesTab } from "@/features/files/FilesTab";

export const Route = createFileRoute("/_builder/projects/$projectId/files")({
  component: FilesTabRoute,
});

function FilesTabRoute() {
  const { projectId } = Route.useParams();
  return <FilesTab projectId={projectId} />;
}
