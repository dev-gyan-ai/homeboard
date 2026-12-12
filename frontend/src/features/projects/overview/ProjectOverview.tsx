import { LayoutDashboardIcon } from "lucide-react";
import { PlaceholderPage } from "@/components/PlaceholderPage";

/** The project's Overview tab. S1-001 placeholder; S1-008 then S1-010 replace it. */
export function ProjectOverview({ projectId }: { projectId: string }) {
  return (
    <div data-project-id={projectId}>
      <PlaceholderPage title="Overview" icon={LayoutDashboardIcon} level={2} />
    </div>
  );
}
