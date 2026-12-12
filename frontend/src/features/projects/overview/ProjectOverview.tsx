import type { ReactNode } from "react";
import { formatDate } from "@/lib/dates";
import { formatMoney } from "@/lib/money";
import { useProject } from "../api";
import { CONTRACT_TYPE_LABELS, contractValueOf } from "../options";
import { ProjectPeopleSection } from "../people/ProjectPeopleSection";
import { ProjectActionsMenu } from "../ProjectActionsMenu";
import { ProjectAddress } from "../ProjectAddress";
import { ProjectStatusControl } from "../ProjectStatusControl";
import { Skeleton } from "@/components/ui/skeleton";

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
 * The project's Overview tab. S1-008 version: the basic facts, status and actions; S1-010
 * replaces it with the job dashboard. Errors (including "not found") are shown by the frame
 * header, so this renders nothing then.
 */
export function ProjectOverview({ projectId }: { projectId: string }) {
  const project = useProject(projectId);

  if (project.isPending) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true">
        <Skeleton className="h-6 w-32" />
        <Skeleton className="h-20 w-full" />
      </div>
    );
  }
  if (project.isError) return null;

  const data = project.data;
  const money = contractValueOf(data);
  return (
    <section aria-labelledby="project-overview-heading" className="flex max-w-3xl flex-col gap-6">
      <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <h2 id="project-overview-heading" className="text-xl font-semibold">
          Overview
        </h2>
        <ProjectActionsMenu project={data} />
      </div>
      <ProjectStatusControl project={data} />
      <dl className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Fact label="Project number">{data.number}</Fact>
        <Fact label="Address">
          <ProjectAddress address={data.address} />
        </Fact>
        <Fact label="Start date">{data.start_date ? formatDate(data.start_date) : notSet}</Fact>
        <Fact label="Projected completion">
          {data.projected_completion_date ? formatDate(data.projected_completion_date) : notSet}
        </Fact>
        {/* The contract type isn't a financial figure: everyone who can see the project sees
            it. Only the contract value needs financials.view (AC9). */}
        <Fact label="Contract type">
          {data.contract_type ? CONTRACT_TYPE_LABELS[data.contract_type] : notSet}
        </Fact>
        {money.visible ? (
          <Fact label="Contract value">
            {money.value !== null ? formatMoney(money.value) : notSet}
          </Fact>
        ) : null}
      </dl>
      <ProjectPeopleSection projectId={data.id} />
    </section>
  );
}
