import { OwnerEstimatesList } from "./OwnerEstimatesList";

/** The project's Estimate tab (S2-005 AC1, AC5). */
export function ProjectEstimatesTab({ projectId }: { projectId: string }) {
  return (
    <section aria-labelledby="project-estimates" className="flex min-w-0 flex-col gap-3">
      <h2 id="project-estimates" className="text-lg font-semibold">
        Estimates
      </h2>
      <OwnerEstimatesList owner={{ type: "project", id: projectId }} />
    </section>
  );
}
