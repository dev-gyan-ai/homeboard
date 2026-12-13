import { createFileRoute, redirect } from "@tanstack/react-router";

export const Route = createFileRoute("/_builder/catalog/")({
  beforeLoad: () => {
    throw redirect({ to: "/catalog/cost-codes", replace: true });
  },
});
