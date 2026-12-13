import {
  useMutation,
  useMutationState,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { toast } from "sonner";
import { api } from "@/api/client";
import { unwrapJson } from "@/api/errors";
import { orgHeaders } from "@/features/orgs/queries";
import type { LeadStatus } from "../options";
import { leadKeys, type Lead, type LeadListItem, type LeadPage } from "../queries";
import { boardKeys } from "./boardQueries";

export const MOVE_ERROR_MESSAGE = "Couldn't move the lead. It's back where it was.";

export type MoveInput = { lead: LeadListItem; to: LeadStatus; lostReason?: string | null };

type Snapshot = [readonly unknown[], LeadPage | undefined][];

/** Newest first: the card goes before the first card created earlier (S1-004 AC4). */
export function insertNewestFirst(items: LeadListItem[], lead: LeadListItem): LeadListItem[] {
  const at = items.findIndex((item) => item.created_at < lead.created_at);
  if (at === -1) return [...items, lead];
  return [...items.slice(0, at), lead, ...items.slice(at)];
}

/**
 * Applies a move to every cached column. Counts change by one; the money totals are left alone
 * (the board marks them pending) and replaced when the refetch lands: no money arithmetic here.
 */
function applyMove(queryClient: QueryClient, orgId: string, lead: LeadListItem, to: LeadStatus) {
  for (const [key, page] of queryClient.getQueriesData<LeadPage>({
    queryKey: boardKeys.all(orgId),
  })) {
    if (!page) continue;
    const status = key[boardKeys.all(orgId).length];
    if (status === lead.status && page.items.some((i) => i.id === lead.id)) {
      queryClient.setQueryData<LeadPage>(key, {
        ...page,
        items: page.items.filter((i) => i.id !== lead.id),
        total_count: Math.max(0, page.total_count - 1),
      });
    } else if (status === to) {
      queryClient.setQueryData<LeadPage>(key, {
        ...page,
        items: insertNewestFirst(page.items, { ...lead, status: to, is_unseen: false }),
        total_count: page.total_count + 1,
      });
    }
  }
}

/**
 * Moves a lead to another stage (S1-004 AC3, AC4): the card moves at once; if the server says
 * no, the board is restored and an error toast is shown. Goes through the S1-003 status endpoint
 * (history, lost reason, locking all live there). Only the moved lead's status is sent.
 */
export function useMoveLead() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: moveKey(orgId),
    mutationFn: async ({ lead, to, lostReason }: MoveInput): Promise<Lead> =>
      unwrapJson(
        await api.POST("/api/v1/leads/{lead_id}/status", {
          params: { path: { lead_id: lead.id } },
          body: { status: to, lost_reason: to === "lost" ? (lostReason ?? null) : null },
          headers: orgHeaders(orgId),
        }),
      ),
    onMutate: async ({ lead, to }): Promise<{ snapshot: Snapshot }> => {
      await queryClient.cancelQueries({ queryKey: boardKeys.all(orgId) });
      const snapshot = queryClient.getQueriesData<LeadPage>({ queryKey: boardKeys.all(orgId) });
      applyMove(queryClient, orgId, lead, to);
      return { snapshot };
    },
    onError: (_error, _input, context) => {
      for (const [key, page] of context?.snapshot ?? []) queryClient.setQueryData(key, page);
      toast.error(MOVE_ERROR_MESSAGE);
    },
    onSettled: async () => {
      await queryClient.invalidateQueries({ queryKey: leadKeys.all(orgId) });
    },
  });
}

function moveKey(orgId: string) {
  return [...leadKeys.all(orgId), "move"] as const;
}

/** Stages whose count and total wait for the server after a move (shown as pending). */
export function usePendingColumns(): Set<LeadStatus> {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const moves = useMutationState({
    filters: { mutationKey: moveKey(orgId), status: "pending" },
    select: (m) => m.state.variables as MoveInput | undefined,
  });
  const pending = new Set<LeadStatus>();
  for (const move of moves) {
    if (!move) continue;
    pending.add(move.lead.status);
    pending.add(move.to);
  }
  return pending;
}
