import { createFileRoute, Outlet } from "@tanstack/react-router";
import { SubShell } from "@/components/layout/SubShell";

export const Route = createFileRoute("/sub")({
  component: () => (
    <SubShell>
      <Outlet />
    </SubShell>
  ),
});
