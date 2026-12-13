import { LEAD_ID, leadPath, me, sam } from "../testData";
import type { FollowUp, LeadFollowUpState, TimelineEntry } from "./queries";

export const TIMELINE = `GET ${leadPath()}/timeline`;
export const ADD_ACTIVITY = `POST ${leadPath()}/activities`;
export const GET_FOLLOW_UP = `GET ${leadPath()}/follow-up`;
export const SET_FOLLOW_UP = `PUT ${leadPath()}/follow-up`;
export const FOLLOW_UPS = "GET /api/v1/lead-follow-ups";
export const activityPath = (id: string) => `/api/v1/lead-activities/${id}`;
export const followUpPath = (id: string) => `/api/v1/lead-follow-ups/${id}`;

export const ORG_TODAY = "2026-12-12";
export const NOTE_ID = "0198f0a0-0000-7000-8000-00000000a001";
export const FOLLOW_UP_ID = "0198f0a0-0000-7000-8000-00000000f001";

export function makeEntry(overrides: Partial<TimelineEntry> = {}): TimelineEntry {
  return {
    id: NOTE_ID,
    type: "note",
    body: "Called about the island.",
    occurred_at: "2026-12-02T15:00:00Z",
    author: me,
    origin: "user",
    from_status: null,
    to_status: null,
    lost_reason: null,
    removed_kind: null,
    edited_at: null,
    can_edit: true,
    ...overrides,
  };
}

export const createdEntry = makeEntry({
  id: "0198f0a0-0000-7000-8000-00000000b001",
  type: "created",
  body: null,
  occurred_at: "2026-12-01T15:00:00Z",
  to_status: "new",
  can_edit: false,
});

export function makeFollowUp(overrides: Partial<FollowUp> = {}): FollowUp {
  return {
    id: FOLLOW_UP_ID,
    lead_id: LEAD_ID,
    lead_title: "Dana kitchen",
    lead_status: "new",
    due_on: "2026-12-15",
    note: "Send revised quote",
    assignee: sam,
    bucket: "upcoming",
    status: "open",
    ...overrides,
  };
}

export function followUpState(followUp: FollowUp | null = null): LeadFollowUpState {
  return { follow_up: followUp, org_today: ORG_TODAY };
}
