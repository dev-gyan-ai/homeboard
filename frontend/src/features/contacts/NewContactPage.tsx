import { useNavigate } from "@tanstack/react-router";
import { toast } from "sonner";
import { ContactForm } from "./ContactForm";
import { useCreateContact } from "./queries";

/** `/contacts/new` (S1-002 AC1). */
export function NewContactPage() {
  const navigate = useNavigate();
  const create = useCreateContact();
  const back = () => {
    void navigate({ to: "/contacts" });
  };
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-semibold">New contact</h1>
      <ContactForm
        submitLabel="Save contact"
        onSubmit={(values, confirmDuplicate) => create.mutateAsync({ values, confirmDuplicate })}
        onSaved={(contact) => {
          toast.success(`${contact.display_name} saved.`);
          back();
        }}
        onCancel={back}
      />
    </div>
  );
}
