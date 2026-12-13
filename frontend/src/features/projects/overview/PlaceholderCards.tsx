import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { BudgetCard } from "./cards/BudgetCard";
import { ChangeOrdersCard } from "./cards/ChangeOrdersCard";
import { DailyLogsCard } from "./cards/DailyLogsCard";
import { InvoicesCard } from "./cards/InvoicesCard";
import { ScheduleCard } from "./cards/ScheduleCard";
import { TasksCard } from "./cards/TasksCard";

/**
 * The slots later sprints fill, in a fixed order (AC5). Each card is its own file under
 * `cards/`. Invoices and Budget are money cards: only for `financials.view`.
 */
export function PlaceholderCards() {
  const canViewFinancials = usePermission(PERM.FINANCIALS_VIEW);
  return (
    <>
      <ScheduleCard />
      <TasksCard />
      <DailyLogsCard />
      <ChangeOrdersCard />
      {canViewFinancials ? <InvoicesCard /> : null}
      {canViewFinancials ? <BudgetCard /> : null}
    </>
  );
}
