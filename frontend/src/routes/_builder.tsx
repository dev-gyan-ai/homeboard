import { createFileRoute, Outlet } from "@tanstack/react-router";
import { BuilderShell } from "@/components/layout/BuilderShell";
import { requireSignedIn } from "@/features/auth/guards";

export const Route = createFileRoute("/_builder")({
  beforeLoad: async ({ context, location }) => {
    const me = await requireSignedIn(context.queryClient, location.href);
    return { me };
  },
  component: () => (
    <BuilderShell>
      <Outlet />
    </BuilderShell>
  ),
});
