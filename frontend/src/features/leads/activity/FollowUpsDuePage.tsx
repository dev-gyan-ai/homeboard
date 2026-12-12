import { BellIcon } from "lucide-react";
import { PlaceholderPage } from "@/components/PlaceholderPage";
import { LeadsSubNav } from "../LeadsSubNav";

/** `/leads/follow-ups`. S1-003 placeholder; S1-005 replaces this component (not the route file). */
export function FollowUpsDuePage() {
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <LeadsSubNav />
      <PlaceholderPage title="Follow-ups" icon={BellIcon} />
    </div>
  );
}
