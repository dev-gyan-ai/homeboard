import { createFileRoute } from "@tanstack/react-router";
import { RequirePermission } from "@/components/RequirePermission";
import { BoardPage } from "@/features/leads/board/BoardPage";
import { PERM } from "@/features/orgs/perms";

export const Route = createFileRoute("/_builder/leads/board")({
  component: () => (
    <RequirePermission anyOf={[PERM.LEADS_MANAGE]}>
      <BoardPage />
    </RequirePermission>
  ),
});
