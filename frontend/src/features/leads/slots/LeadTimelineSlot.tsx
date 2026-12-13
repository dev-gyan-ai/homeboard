import type { ReactNode } from "react";
import { ActivityComposer } from "../activity/ActivityComposer";
import { LeadTimeline } from "../activity/LeadTimeline";

/**
 * The last section of the lead detail page, filled by S1-005: the activity composer and the
 * timeline. Below `md` the composer comes after the timeline and sticks to the bottom of the
 * screen while the section is in view; from `md` up it sits above the timeline. The props type is
 * the contract S1-003 relies on.
 */
export const LeadTimelineSlot: (props: { leadId: string }) => ReactNode = ({ leadId }) => (
  <section aria-labelledby={`timeline-${leadId}`} className="flex min-w-0 flex-col gap-3">
    <h2 id={`timeline-${leadId}`} className="text-lg font-semibold">
      Activity
    </h2>
    <ActivityComposer leadId={leadId} className="order-last md:order-none" />
    <LeadTimeline leadId={leadId} />
  </section>
);
