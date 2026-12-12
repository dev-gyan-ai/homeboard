import { z } from "zod";
import { LEAD_SOURCES, PROJECT_TYPES, type LeadSource, type ProjectType } from "./options";

/**
 * The leads view (list or board) and the shared filters, remembered per user and organization on
 * this device (S1-004 AC6). Stored in `localStorage["bm.leads.prefs.<userId>.<orgId>"]`. Holds
 * only option values and a teammate id: nothing sensitive.
 */
export type LeadsPrefs = {
  view: "list" | "board";
  salespersonId?: string;
  source?: LeadSource;
  projectType?: ProjectType;
};

const prefsSchema = z.object({
  view: z.enum(["list", "board"]).catch("list"),
  salespersonId: z.uuid().optional().catch(undefined),
  source: z.enum(LEAD_SOURCES).optional().catch(undefined),
  projectType: z.enum(PROJECT_TYPES).optional().catch(undefined),
});

export function leadsPrefsKey(userId: string, orgId: string): string {
  return `bm.leads.prefs.${userId}.${orgId}`;
}

/** The stored preferences, or null when none (or unreadable: storage blocked or bad JSON). */
export function getLeadsPrefs(userId: string, orgId: string): LeadsPrefs | null {
  let raw: string | null;
  try {
    raw = globalThis.localStorage.getItem(leadsPrefsKey(userId, orgId));
  } catch {
    return null;
  }
  if (!raw) return null;
  let json: unknown;
  try {
    json = JSON.parse(raw);
  } catch {
    return null;
  }
  const parsed = prefsSchema.safeParse(json);
  if (!parsed.success) return null;
  const prefs: LeadsPrefs = { view: parsed.data.view };
  if (parsed.data.salespersonId) prefs.salespersonId = parsed.data.salespersonId;
  if (parsed.data.source) prefs.source = parsed.data.source;
  if (parsed.data.projectType) prefs.projectType = parsed.data.projectType;
  return prefs;
}

/** Replaces the stored preferences. Storage that is blocked or full is ignored. */
export function setLeadsPrefs(userId: string, orgId: string, prefs: LeadsPrefs): void {
  try {
    globalThis.localStorage.setItem(leadsPrefsKey(userId, orgId), JSON.stringify(prefs));
  } catch {
    // Only the device memory is lost; the view still works.
  }
}
