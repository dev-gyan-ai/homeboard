import { vi } from "vitest";
import { stubApi, type Handler } from "@/test/api";
import { jsonResponse } from "@/test/render";
import { DESKTOP_QUERY } from "@/lib/useMediaQuery";
import { LEAD_STATUSES, type LeadStatus } from "../options";
import { LEADS, TEAM, leadPage, makeLead, makeLeadItem, team } from "../testData";
import type { LeadListItem } from "../queries";

export const STATUS_PATH = (id: string) => `POST /api/v1/leads/${id}/status`;

export function card(id: number, status: LeadStatus, overrides: Partial<LeadListItem> = {}) {
  return makeLeadItem({
    id: `0198f0a0-0000-7000-8000-0000000d${String(id).padStart(4, "0")}`,
    title: `Lead ${String(id)}`,
    status,
    ...overrides,
  });
}

/** Media queries the test wants to match: the desktop one for the columns, none for a phone. */
export function stubMedia(...matching: string[]) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: matching.includes(query),
    media: query,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}
export const desktop = () => {
  stubMedia(DESKTOP_QUERY);
};
export const phone = () => {
  stubMedia();
};

/**
 * Stubs the per-status list calls and, like the server, every card's status endpoint (it moves
 * the card, so refetches after a move agree with the optimistic board). `columns` holds the
 * cards per status, newest first; `totals` overrides `total_count` / `estimated_value_total`;
 * `extra` adds or overrides routes.
 */
export function stubBoard(
  columns: Partial<Record<LeadStatus, LeadListItem[]>>,
  totals: Partial<Record<LeadStatus, { count?: number; value?: string }>> = {},
  extra: Record<string, Handler> = {},
) {
  const state = new Map<LeadStatus, LeadListItem[]>(
    LEAD_STATUSES.map((s) => [s, [...(columns[s] ?? [])]]),
  );
  const moves: Record<string, Handler> = {};
  const bodies: { status: LeadStatus; lost_reason: string | null }[] = [];
  for (const lead of [...state.values()].flat()) {
    moves[STATUS_PATH(lead.id)] = async (request) => {
      const body = (await request.json()) as { status: LeadStatus; lost_reason: string | null };
      bodies.push(body);
      for (const [s, items] of state)
        state.set(
          s,
          items.filter((i) => i.id !== lead.id),
        );
      const target = state.get(body.status) ?? [];
      state.set(body.status, [{ ...lead, status: body.status }, ...target]);
      return jsonResponse(makeLead({ id: lead.id, status: body.status }));
    };
  }
  const api = stubApi({
    [LEADS]: (request) => {
      const params = new URL(request.url).searchParams;
      const status = params.get("status") as LeadStatus | null;
      if (!status || !LEAD_STATUSES.includes(status)) return jsonResponse(leadPage([]));
      const items = state.get(status) ?? [];
      const t = totals[status];
      return jsonResponse(
        leadPage(items, {
          total_count: t?.count ?? items.length,
          estimated_value_total: t?.value ?? "0.00",
        }),
      );
    },
    [TEAM]: () => jsonResponse(team),
    ...moves,
    ...extra,
  });
  return {
    ...api,
    /** The status request bodies, in order. */
    bodies,
    /** The list requests the board made, as query strings. */
    listParams: () =>
      api.calls.filter((c) => c.key === LEADS).map((c) => new URL(c.request.url).searchParams),
  };
}
