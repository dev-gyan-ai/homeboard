import { FileTextIcon } from "lucide-react";
import { PlaceholderPage } from "@/components/PlaceholderPage";

/** The project's Files tab. S1-001 placeholder; S1-011 replaces it. */
export function FilesTab({ projectId }: { projectId: string }) {
  return (
    <div data-project-id={projectId}>
      <PlaceholderPage title="Files" icon={FileTextIcon} level={2} />
    </div>
  );
}
