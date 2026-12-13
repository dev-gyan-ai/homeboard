import { useQuery } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { LeadsSubNav } from "../LeadsSubNav";
import { LeadFormSettingsView } from "./LeadFormSettings";
import { leadFormsQuery } from "./queries";

/** `/leads/website-form` (S1-007): the builder's controls for the public lead form. */
export function LeadFormSettingsPage() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const query = useQuery(leadFormsQuery(orgId));

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <LeadsSubNav />
      <h1 className="text-2xl font-semibold">Website form</h1>
      {query.isPending ? (
        <p role="status" className="text-muted-foreground">
          Loading the form settings…
        </p>
      ) : query.isError ? (
        <div role="alert" className="flex flex-col items-start gap-2">
          <p>We couldn&apos;t load the form settings.</p>
          <button
            type="button"
            className="min-h-11 rounded-md border px-4 text-sm font-medium"
            onClick={() => void query.refetch()}
          >
            Try again
          </button>
        </div>
      ) : (
        <LeadFormSettingsView form={query.data} />
      )}
    </div>
  );
}
