import type { ReactNode } from "react";
import { formatDate } from "@/lib/dates";
import { CONTRACT_TYPE_LABELS, type Project } from "../options";
import { ProjectActionsMenu } from "../ProjectActionsMenu";
import { ProjectAddress } from "../ProjectAddress";
import { ProjectStatusControl } from "../ProjectStatusControl";
import type { ProjectOverviewData } from "./api";
import { TimelineBadge } from "./TimelineBadge";

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="min-w-0 [overflow-wrap:anywhere]">{children}</dd>
    </div>
  );
}

const notSet = <span className="text-muted-foreground">Not set</span>;

/**
 * The first screen (AC1, AC3, AC4, AC9, AC10): status, the next date and the address come
 * first. `project` is the freshest copy (the detail query updates the moment a status changes).
 */
export function OverviewHeader({
  project,
  overview,
}: {
  project: Project;
  overview: ProjectOverviewData;
}) {
  const { people, manager, timeline } = overview;
  const clients = people.clients.map((c) => c.display_name);
  return (
    <section aria-label="Job summary" className="flex flex-col gap-4 rounded-lg border p-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <ProjectStatusControl project={project} />
        <TimelineBadge timeline={timeline} />
      </div>
      <dl className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Fact label="Address">
          <ProjectAddress address={project.address} />
        </Fact>
        <Fact label="Client">
          {clients.length > 0 ? (
            clients.join(", ")
          ) : (
            <span className="text-muted-foreground">No client assigned</span>
          )}
        </Fact>
        <Fact label="Start date">
          {project.start_date ? formatDate(project.start_date) : notSet}
        </Fact>
        <Fact label="Projected completion">
          {project.projected_completion_date
            ? formatDate(project.projected_completion_date)
            : notSet}
        </Fact>
        <Fact label="Contract type">
          {project.contract_type ? CONTRACT_TYPE_LABELS[project.contract_type] : notSet}
        </Fact>
        <Fact label="Project manager">
          {manager ? (
            manager.name
          ) : (
            <span className="text-muted-foreground">No manager assigned</span>
          )}
        </Fact>
        <Fact label="Project number">{project.number}</Fact>
      </dl>
      <ProjectActionsMenu project={project} />
    </section>
  );
}
