import type { ReactNode } from "react";
import { FollowUpControl } from "../activity/FollowUpControl";
import type { Lead } from "../queries";

/**
 * Slot under the lead detail header, filled by S1-005 with the follow-up control. The props type
 * is the contract S1-003 relies on.
 */
export const LeadFollowUpSlot: (props: { lead: Lead }) => ReactNode = ({ lead }) => (
  <FollowUpControl lead={lead} />
);
