import { createFileRoute } from "@tanstack/react-router";

export const Route = createFileRoute("/portal/")({
  component: () => <h1 className="text-2xl font-semibold">Client portal home</h1>,
});
