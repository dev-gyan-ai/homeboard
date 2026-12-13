import { PlaceholderPage } from "@/components/PlaceholderPage";

/** The project's Estimate tab (S2-001 placeholder, replaced by S2-005). */
export function ProjectEstimatesTab({ projectId }: { projectId: string }) {
  return (
    <div data-project-id={projectId}>
      <PlaceholderPage title="Estimates" level={2} />
    </div>
  );
}
