import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { toast } from "sonner";
import { meQuery } from "@/features/auth/meQuery";
import { LeadForm } from "./LeadForm";
import { useCreateLead } from "./queries";
import { emptyLeadValues, toLeadPayload } from "./schemas";

/** `/leads/new` (S1-003 AC1): status is always New; the salesperson starts as the current user. */
export function LeadCreatePage() {
  const navigate = useNavigate();
  const create = useCreateLead();
  const userId = useQuery(meQuery).data?.user.id ?? null;

  return (
    <div className="flex min-w-0 flex-col gap-4">
      <Link
        to="/leads"
        className="inline-flex min-h-11 items-center self-start text-sm text-primary underline"
      >
        Back to leads
      </Link>
      <h1 className="text-2xl font-semibold">New lead</h1>
      <LeadForm
        mode="create"
        submitLabel="Save lead"
        defaultValues={emptyLeadValues(userId)}
        onSubmit={(values) => create.mutateAsync(toLeadPayload(values))}
        onSaved={(lead) => {
          if (!lead) return;
          toast.success(`${lead.title} saved.`);
          void navigate({ to: "/leads/$leadId", params: { leadId: lead.id } });
        }}
        onCancel={() => {
          void navigate({ to: "/leads" });
        }}
      />
    </div>
  );
}
