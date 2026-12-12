import { createFileRoute, Outlet } from "@tanstack/react-router";
import { BuilderShell } from "@/components/layout/BuilderShell";

export const Route = createFileRoute("/_builder")({
  component: () => (
    <BuilderShell>
      <Outlet />
    </BuilderShell>
  ),
});
