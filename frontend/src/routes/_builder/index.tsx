import { createFileRoute } from "@tanstack/react-router";
import { SystemStatusCard } from "@/features/system/SystemStatusCard";

export const Route = createFileRoute("/_builder/")({
  component: BuilderHome,
});

function BuilderHome() {
  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <h1 className="text-2xl font-semibold">Home</h1>
      <SystemStatusCard />
    </div>
  );
}
