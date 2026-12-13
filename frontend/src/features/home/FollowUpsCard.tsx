import { Link } from "@tanstack/react-router";
import { Badge } from "@/components/ui/badge";
import { formatCalendarDate } from "@/features/leads/format";
import { CardFrame, rowLinkClass, seeAllClass } from "./CardFrame";
import { useFollowUpsDue } from "./queries";

/** "Follow-ups due" (S1-014 AC2): the signed-in user's overdue and due-today follow-ups. */
export function FollowUpsCard() {
  const query = useFollowUpsDue(true);
  const data = query.data;
  const empty = data !== undefined && data.overdue_count + data.due_today_count === 0;
  return (
    <CardFrame
      title="Follow-ups due"
      name="follow-ups"
      isPending={query.isPending}
      isError={query.isError}
      onRetry={() => void query.refetch()}
    >
      {data ? (
        <div className="flex flex-col gap-2">
          {empty ? (
            <p>No follow-ups due</p>
          ) : (
            <>
              <p className="font-medium">
                {`${String(data.overdue_count)} overdue · ${String(data.due_today_count)} due today`}
              </p>
              <ul className="flex flex-col">
                {data.items.map((item) => (
                  <li key={item.id}>
                    <Link
                      to="/leads/$leadId"
                      params={{ leadId: item.lead_id }}
                      className={rowLinkClass}
                    >
                      <span className="min-w-0 flex-1 truncate font-medium">{item.lead_title}</span>
                      <span className="text-sm text-muted-foreground">
                        {formatCalendarDate(item.due_on)}
                      </span>
                      {item.bucket === "overdue" ? (
                        <Badge variant="destructive">Overdue</Badge>
                      ) : null}
                    </Link>
                  </li>
                ))}
              </ul>
            </>
          )}
          <Link to="/leads/follow-ups" className={seeAllClass}>
            See all follow-ups
          </Link>
        </div>
      ) : null}
    </CardFrame>
  );
}
