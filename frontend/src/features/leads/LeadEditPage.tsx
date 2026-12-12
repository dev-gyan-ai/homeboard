import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useRouteContext } from "@tanstack/react-router";
import { toast } from "sonner";
import { Skeleton } from "@/components/ui/skeleton";
import { LeadForm } from "./LeadForm";
import { LeadLoadError } from "./LeadLoadError";
import { leadQuery, useUpdateLead, type Lead } from "./queries";
import { changedFields, leadToFormValues, toLeadPayload } from "./schemas";

function EditForm({ lead }: { lead: Lead }) {
  const navigate = useNavigate();
  const update = useUpdateLead(lead.id);
  const initial = leadToFormValues(lead);
  const back = () => {
    void navigate({ to: "/leads/$leadId", params: { leadId: lead.id } });
  };
  return (
    <LeadForm
      mode="edit"
      submitLabel="Save changes"
      defaultValues={initial}
      onSubmit={async (values) => {
        // Send only what changed; `contacts`, when changed, replaces the whole set.
        const diff = changedFields(toLeadPayload(initial), toLeadPayload(values));
        if (Object.keys(diff).length === 0) return null;
        return update.mutateAsync(diff);
      }}
      onSaved={(saved) => {
        toast.success(saved ? "Lead saved." : "No changes to save.");
        back();
      }}
      onCancel={back}
    />
  );
}

/** `/leads/$leadId/edit` (S1-003 AC6). */
export function LeadEditPage({ leadId }: { leadId: string }) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  // A fresh copy, so the form never starts from a stale cache entry.
  const query = useQuery({ ...leadQuery(orgId, leadId), staleTime: 0, retry: false });

  if (query.isPending) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true" aria-label="Loading lead">
        <Skeleton className="h-8 w-48" />
        <Skeleton className="h-64 w-full max-w-2xl" />
      </div>
    );
  }
  if (query.isError) {
    return (
      <LeadLoadError
        error={query.error}
        onRetry={() => {
          void query.refetch();
        }}
      />
    );
  }
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <Link
        to="/leads/$leadId"
        params={{ leadId }}
        className="inline-flex min-h-11 items-center self-start text-sm text-primary underline"
      >
        Back to lead
      </Link>
      <h1 className="text-2xl font-semibold [overflow-wrap:anywhere]">{`Edit ${query.data.title}`}</h1>
      <EditForm key={query.data.updated_at} lead={query.data} />
    </div>
  );
}
