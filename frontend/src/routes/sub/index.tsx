import { createFileRoute } from "@tanstack/react-router";

export const Route = createFileRoute("/sub/")({
  component: () => <h1 className="text-2xl font-semibold">Subcontractor portal home</h1>,
});
