import type { ReactNode } from "react";
import type { Lead } from "../queries";

/**
 * Slot under the lead detail header. S1-003 stub (renders nothing); S1-005 owns this file and
 * fills it with the follow-up control. The props type is the contract S1-005 keeps.
 */
export const LeadFollowUpSlot: (props: { lead: Lead }) => ReactNode = () => null;
