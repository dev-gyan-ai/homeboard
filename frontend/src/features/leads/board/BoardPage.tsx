import { SquareKanbanIcon } from "lucide-react";
import { PlaceholderPage } from "@/components/PlaceholderPage";
import { LeadsSubNav } from "../LeadsSubNav";

/** `/leads/board`. S1-003 placeholder; S1-004 replaces this component (not the route file). */
export function BoardPage() {
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <LeadsSubNav />
      <PlaceholderPage title="Lead board" icon={SquareKanbanIcon} />
    </div>
  );
}
