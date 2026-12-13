import { usePermission, useAnyPermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { SystemStatusCard } from "@/features/system/SystemStatusCard";
import { ActiveJobsCard } from "./ActiveJobsCard";
import { CashDueCard } from "./CashDueCard";
import { FollowUpsCard } from "./FollowUpsCard";
import { GettingStartedCard } from "./GettingStartedCard";
import { LeadsCard } from "./LeadsCard";
import { OverdueItemsCard } from "./OverdueItemsCard";
import { TodayScheduleCard } from "./TodayScheduleCard";

/**
 * The organization home screen (S1-014). One column below `md` in priority order (Follow-ups
 * due, Leads, Active jobs, then the placeholders); a grid above. A card the user's role can't
 * use is not rendered, and its endpoint is never called.
 */
export function HomeDashboard() {
  const canLeads = usePermission(PERM.LEADS_MANAGE);
  const canJobs = useAnyPermission(PERM.PROJECTS_VIEW_ALL, PERM.PROJECTS_VIEW_ASSIGNED);
  const canMoney = usePermission(PERM.FINANCIALS_VIEW);
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-semibold">Dashboard</h1>
      <GettingStartedCard />
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        {canLeads ? <FollowUpsCard /> : null}
        {canLeads ? <LeadsCard /> : null}
        {canJobs ? <ActiveJobsCard /> : null}
        <TodayScheduleCard />
        <OverdueItemsCard />
        {canMoney ? <CashDueCard /> : null}
        <SystemStatusCard />
      </div>
    </div>
  );
}
