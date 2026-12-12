import { createFileRoute, Outlet } from "@tanstack/react-router";
import { AccountLayout } from "@/components/layout/AccountLayout";
import { requireSignedIn } from "@/features/auth/guards";

// Signed in, but no organization needed: creating or picking one.
export const Route = createFileRoute("/_account")({
  beforeLoad: async ({ context, location }) => {
    const me = await requireSignedIn(context.queryClient, location.href);
    return { me };
  },
  component: () => (
    <AccountLayout>
      <Outlet />
    </AccountLayout>
  ),
});
