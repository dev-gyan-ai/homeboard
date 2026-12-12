import { Link } from "@tanstack/react-router";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { EmailLink, PhoneLink } from "./ContactLinks";
import type { Contact } from "./queries";
import { CONTACT_TYPE_LABELS } from "./schemas";

function ContactName({ contact }: { contact: Contact }) {
  return (
    <Link
      to="/contacts/$contactId"
      params={{ contactId: contact.id }}
      className="inline-flex min-h-11 max-w-full items-center font-medium break-words underline-offset-4 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
    >
      {contact.display_name}
    </Link>
  );
}

/**
 * The contact list (S1-002 AC3, AC9): a table from the `md` breakpoint up, cards below it. Each
 * phone and email is a tap-to-call or tap-to-email link with a 44 px target.
 */
export function ContactList({ contacts }: { contacts: Contact[] }) {
  return (
    <>
      <ul aria-label="Contacts" className="flex flex-col gap-3 md:hidden">
        {contacts.map((contact) => (
          <li key={contact.id} className="flex flex-col rounded-xl border p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <ContactName contact={contact} />
              <Badge variant="secondary">{CONTACT_TYPE_LABELS[contact.type]}</Badge>
            </div>
            {contact.name && contact.company ? (
              <p className="text-sm text-muted-foreground">{contact.company}</p>
            ) : null}
            {contact.trade ? (
              <p className="text-sm text-muted-foreground">{contact.trade}</p>
            ) : null}
            {contact.phone ? <PhoneLink phone={contact.phone} /> : null}
            {contact.email ? <EmailLink email={contact.email} /> : null}
          </li>
        ))}
      </ul>
      <div className="hidden md:block">
        <Table aria-label="Contacts table">
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead>
              <TableHead>Type</TableHead>
              <TableHead>Company</TableHead>
              <TableHead>Phone</TableHead>
              <TableHead>Email</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {contacts.map((contact) => (
              <TableRow key={contact.id}>
                <TableCell>
                  <ContactName contact={contact} />
                </TableCell>
                <TableCell>
                  <Badge variant="secondary">{CONTACT_TYPE_LABELS[contact.type]}</Badge>
                  {contact.trade ? (
                    <span className="ml-2 text-sm text-muted-foreground">{contact.trade}</span>
                  ) : null}
                </TableCell>
                <TableCell>{contact.name ? (contact.company ?? "") : ""}</TableCell>
                <TableCell>{contact.phone ? <PhoneLink phone={contact.phone} /> : null}</TableCell>
                <TableCell>{contact.email ? <EmailLink email={contact.email} /> : null}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </>
  );
}
