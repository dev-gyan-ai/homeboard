import { useQuery } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { Badge } from "@/components/ui/badge";
import { followUpsDueQuery } from "./queries";

/**
 * "Overdue" on a lead card or row (S1-005 AC6) when the lead's open follow-up is overdue in the
 * organization's time zone (the server's `bucket`). Every badge on a screen shares one cached
 * `scope=all` request. Renders nothing while loading or if the request fails.
 */
export function OverdueBadge({ leadId }: { leadId: string }) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const query = useQuery(followUpsDueQuery(orgId, "all"));
  const overdue = query.data?.some((f) => f.lead_id === leadId && f.bucket === "overdue");
  return overdue ? <Badge variant="destructive">Overdue</Badge> : null;
}
