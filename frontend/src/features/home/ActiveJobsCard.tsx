import { Link } from "@tanstack/react-router";
import { formatCalendarDate } from "@/features/leads/format";
import { formatMoney } from "@/lib/money";
import { CardFrame, rowLinkClass, seeAllClass } from "./CardFrame";
import { useActiveJobs } from "./queries";

/** "Active jobs" (S1-014 AC3): in-progress projects the user may see. The contract value shows
 * only when the server sent it (`financials.view`). */
export function ActiveJobsCard() {
  const query = useActiveJobs(true);
  const data = query.data;
  return (
    <CardFrame
      title="Active jobs"
      name="active-jobs"
      isPending={query.isPending}
      isError={query.isError}
      onRetry={() => void query.refetch()}
    >
      {data ? (
        <div className="flex flex-col gap-2">
          {data.items.length === 0 ? (
            <p>No active jobs</p>
          ) : (
            <ul className="flex flex-col">
              {data.items.map((job) => (
                <li key={job.id}>
                  <Link
                    to="/projects/$projectId"
                    params={{ projectId: job.id }}
                    className={`${rowLinkClass} flex-wrap`}
                  >
                    <span className="min-w-0 flex-1 font-medium [overflow-wrap:anywhere]">
                      {job.name}
                    </span>
                    <span className="text-sm text-muted-foreground">{job.number}</span>
                    {job.client_names.length > 0 ? (
                      <span className="basis-full text-sm text-muted-foreground">
                        {job.client_names.join(", ")}
                      </span>
                    ) : null}
                    {job.projected_completion_date ? (
                      <span className="text-sm text-muted-foreground">
                        {`Due ${formatCalendarDate(job.projected_completion_date)}`}
                      </span>
                    ) : null}
                    {job.contract_value ? (
                      <span className="ml-auto text-sm font-medium">
                        {formatMoney(job.contract_value)}
                      </span>
                    ) : null}
                  </Link>
                </li>
              ))}
            </ul>
          )}
          <Link to="/projects" search={{ status: ["in_progress"] }} className={seeAllClass}>
            All projects
          </Link>
        </div>
      ) : null}
    </CardFrame>
  );
}
