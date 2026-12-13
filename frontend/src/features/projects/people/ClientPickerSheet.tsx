import { useEffect, useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ContactForm } from "@/features/contacts/ContactForm";
import { contactsInfiniteQuery, useCreateContact, type Contact } from "@/features/contacts/queries";
import { peopleErrorMessage, useAddClient } from "./api";
import { PickerRow, PickerSheet } from "./PickerSheet";

const DEBOUNCE_MS = 250;
const PAGE_SIZE = 50;

function secondaryLine(contact: Contact): string | undefined {
  const parts = [contact.company, contact.email ?? contact.phone].filter(
    (part): part is string => Boolean(part) && part !== contact.display_name,
  );
  return parts.length > 0 ? parts.join(" · ") : undefined;
}

/**
 * Pick client contacts for a project (AC2, AC10): searches the organization's contacts of type
 * Client. Contacts already on the project show as checked. "Create new client" shows the
 * contacts form (S1-002) and links the new contact when it is saved. Needs `contacts.manage`
 * (the contacts list endpoint); the section only offers it with `projects.manage`.
 */
export function ClientPickerSheet({
  projectId,
  onProject,
  open,
  onOpenChange,
}: {
  projectId: string;
  onProject: ReadonlySet<string>;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const add = useAddClient(projectId);
  const create = useCreateContact();
  const [search, setSearch] = useState("");
  const [term, setTerm] = useState("");
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());
  const [creating, setCreating] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const timer = setTimeout(() => {
      setTerm(search.trim());
    }, DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [search]);

  const results = useInfiniteQuery({
    ...contactsInfiniteQuery(orgId, { q: term, type: "client" }, PAGE_SIZE),
    enabled: open && !creating,
  });

  function close() {
    setSearch("");
    setTerm("");
    setPicked(new Set());
    setCreating(false);
    onOpenChange(false);
  }

  /** Link each contact in turn; stop at the first failure (already-linked ones are kept). */
  async function link(contactIds: string[]): Promise<boolean> {
    setSaving(true);
    try {
      for (const contactId of contactIds) {
        await add.mutateAsync(contactId);
      }
      return true;
    } catch (err) {
      toast.error(peopleErrorMessage(err));
      return false;
    } finally {
      setSaving(false);
    }
  }

  async function done() {
    if (picked.size === 0 || (await link([...picked]))) close();
  }

  const contacts = results.data?.pages.flatMap((page) => page.items) ?? [];

  let body;
  if (creating) {
    body = (
      <div className="pb-4">
        <ContactForm
          clientOnly
          submitLabel="Save and add client"
          onSubmit={(values, confirmDuplicate) => create.mutateAsync({ values, confirmDuplicate })}
          onSaved={(contact) => {
            void link([contact.id]).then((ok) => {
              if (ok) close();
              else setCreating(false);
            });
          }}
          onCancel={() => {
            setCreating(false);
          }}
        />
      </div>
    );
  } else if (results.isPending) {
    body = <p className="py-3 text-sm text-muted-foreground">Loading clients…</p>;
  } else if (results.isError) {
    body = (
      <p role="alert" className="py-3 text-sm text-destructive">
        We couldn&apos;t load your clients.
      </p>
    );
  } else if (contacts.length === 0) {
    body = (
      <p className="py-3 text-sm text-muted-foreground">
        {term ? "No clients match your search." : "You have no client contacts yet."}
      </p>
    );
  } else {
    body = (
      <>
        <ul aria-label="Clients" className="flex flex-col gap-1 pb-2">
          {contacts.map((contact) => {
            const already = onProject.has(contact.id);
            const line = secondaryLine(contact);
            return (
              <PickerRow
                key={contact.id}
                checked={already || picked.has(contact.id)}
                locked={already}
                primary={contact.display_name}
                secondary={already ? ["On this project", line].filter(Boolean).join(" · ") : line}
                onToggle={() => {
                  setPicked((current) => {
                    const next = new Set(current);
                    if (next.has(contact.id)) next.delete(contact.id);
                    else next.add(contact.id);
                    return next;
                  });
                }}
              />
            );
          })}
        </ul>
        {results.hasNextPage ? (
          <Button
            type="button"
            variant="outline"
            className="mb-2 h-11 w-full"
            disabled={results.isFetchingNextPage}
            onClick={() => {
              void results.fetchNextPage();
            }}
          >
            {results.isFetchingNextPage ? "Loading…" : "Load more"}
          </Button>
        ) : null}
      </>
    );
  }

  return (
    <PickerSheet
      open={open}
      onOpenChange={(next) => {
        if (!next) close();
        else onOpenChange(true);
      }}
      title={creating ? "New client" : "Add clients"}
      description="Clients are linked to the project. They get no access or email yet."
      searchLabel="Search clients"
      search={search}
      onSearchChange={setSearch}
      onDone={() => {
        if (creating) close();
        else void done();
      }}
      doneLabel={
        creating ? "Close" : picked.size > 0 ? `Done (add ${String(picked.size)})` : "Done"
      }
      pending={saving}
      hideSearch={creating}
      footer={
        creating ? null : (
          <Button
            type="button"
            variant="outline"
            className="h-11 w-full"
            onClick={() => {
              setCreating(true);
            }}
          >
            Create new client
          </Button>
        )
      }
    >
      {body}
    </PickerSheet>
  );
}
