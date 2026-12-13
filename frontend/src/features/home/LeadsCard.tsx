import { Link } from "@tanstack/react-router";
import { OPEN_LEAD_STATUSES } from "@/features/leads/options";
import { formatMoney } from "@/lib/money";
import { CardFrame, rowLinkClass } from "./CardFrame";
import { useLeadsSummary } from "./queries";

/** "Leads" (S1-014 AC1): New count, open count and open estimated value, each linking to the
 * pipeline filtered to match. */
export function LeadsCard() {
  const query = useLeadsSummary(true);
  const data = query.data;
  return (
    <CardFrame
      title="Leads"
      name="leads"
      isPending={query.isPending}
      isError={query.isError}
      onRetry={() => void query.refetch()}
    >
      {data ? (
        <div className="flex flex-col gap-1">
          <Link to="/leads" search={{ status: ["new"] }} className={rowLinkClass}>
            <span className="text-2xl font-semibold">{data.new_count}</span>
            <span>{data.new_count === 0 ? "No new leads" : "New leads"}</span>
          </Link>
          <Link to="/leads" search={{ status: [...OPEN_LEAD_STATUSES] }} className={rowLinkClass}>
            <span className="text-2xl font-semibold">{data.open_count}</span>
            <span>Open leads</span>
            <span className="ml-auto font-medium">{formatMoney(data.open_value)}</span>
          </Link>
        </div>
      ) : null}
    </CardFrame>
  );
}
