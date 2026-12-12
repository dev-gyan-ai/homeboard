import { GlobeIcon } from "lucide-react";
import { PlaceholderPage } from "@/components/PlaceholderPage";
import { LeadsSubNav } from "../LeadsSubNav";

/** `/leads/website-form`. S1-003 placeholder; S1-007 replaces this component (not the route file). */
export function LeadFormSettingsPage() {
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <LeadsSubNav />
      <PlaceholderPage title="Website form" icon={GlobeIcon} />
    </div>
  );
}
