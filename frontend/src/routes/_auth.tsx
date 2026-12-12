import { createFileRoute, Outlet } from "@tanstack/react-router";
import { AuthLayout } from "@/components/layout/AuthLayout";

// Public layout. The "already signed in" redirect lives on sign-in and sign-up only, so the
// emailed verify and reset links still work for a visitor who happens to be signed in.
export const Route = createFileRoute("/_auth")({
  component: () => (
    <AuthLayout>
      <Outlet />
    </AuthLayout>
  ),
});
