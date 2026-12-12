import { createFileRoute } from "@tanstack/react-router";
import { SystemStatusCard } from "@/features/system/SystemStatusCard";

export const Route = createFileRoute("/_builder/")({
  component: BuilderDashboard,
});

function BuilderDashboard() {
  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <h1 className="text-2xl font-semibold">Dashboard</h1>
      <SystemStatusCard />
    </div>
  );
}
