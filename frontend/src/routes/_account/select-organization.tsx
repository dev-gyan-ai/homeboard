import { createFileRoute } from "@tanstack/react-router";
import { SelectOrganization } from "@/features/orgs/SelectOrganization";

interface SelectSearch {
  redirect?: string;
}

export const Route = createFileRoute("/_account/select-organization")({
  validateSearch: (search: Record<string, unknown>): SelectSearch =>
    typeof search["redirect"] === "string" ? { redirect: search["redirect"] } : {},
  component: SelectOrganizationPage,
});

function SelectOrganizationPage() {
  const { me } = Route.useRouteContext();
  const { redirect } = Route.useSearch();
  return <SelectOrganization memberships={me.memberships} redirect={redirect} />;
}
