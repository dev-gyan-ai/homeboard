import { useEffect, useId, useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { ApiError, errorDetails } from "@/api/errors";
import { Link, useNavigate, useRouteContext, useSearch } from "@tanstack/react-router";
import { ContactIcon, PlusIcon, SearchXIcon } from "lucide-react";
import { z } from "zod";
import { EmptyState } from "@/components/EmptyState";
import { LoadMoreButton } from "@/components/LoadMoreButton";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { flattenPages } from "@/lib/pagination";
import { ContactList } from "./ContactList";
import { INVALID_CHARACTERS_MESSAGE } from "./messages";
import { contactsInfiniteQuery, type ContactFilters } from "./queries";
import { CONTACT_TYPES, CONTACT_TYPE_LABELS } from "./schemas";

const SEARCH_DEBOUNCE_MS = 250;

// Invalid values in the URL are ignored (S1-002 technical approach).
const searchSchema = z.object({
  q: z.string().trim().max(100).optional().catch(undefined),
  type: z.enum(CONTACT_TYPES).optional().catch(undefined),
});

const selectClass =
  "h-11 w-full min-w-0 rounded-md border border-input bg-background px-3 text-base shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 md:text-sm";

function parseFilters(raw: unknown): ContactFilters {
  const parsed = searchSchema.safeParse(raw);
  return parsed.success
    ? { q: parsed.data.q ?? "", type: parsed.data.type ?? "" }
    : { q: "", type: "" };
}

/** Contacts home (S1-002 AC3, AC9, AC10): search, type filter, paginated list, empty states. */
export function ContactsPage() {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const navigate = useNavigate();
  const filters = parseFilters(useSearch({ strict: false }));
  const searchId = useId();
  const typeId = useId();
  const [text, setText] = useState(filters.q);

  // The URL is the source of truth: when it changes from outside (for example the "Contacts"
  // nav link clears q), the box follows. Our own debounced writes match the box and are ignored.
  const [seenQ, setSeenQ] = useState(filters.q);
  if (seenQ !== filters.q) {
    setSeenQ(filters.q);
    if (filters.q !== text.trim()) setText(filters.q);
  }

  // Debounce the box into the URL, which is the single source of truth for the query.
  useEffect(() => {
    const trimmed = text.trim();
    if (trimmed === filters.q) return;
    const timer = setTimeout(() => {
      void navigate({
        to: "/contacts",
        search: { q: trimmed || undefined, type: filters.type || undefined },
        replace: true,
      });
    }, SEARCH_DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [text, filters.q, filters.type, navigate]);

  const query = useInfiniteQuery(contactsInfiniteQuery(orgId, filters));
  const contacts = flattenPages(query.data);
  const filtered = filters.q !== "" || filters.type !== "";

  let body;
  if (query.isPending) {
    body = (
      <div className="flex flex-col gap-3" aria-busy="true" aria-label="Loading contacts">
        <Skeleton className="h-20 w-full" />
        <Skeleton className="h-20 w-full" />
        <Skeleton className="h-20 w-full" />
      </div>
    );
  } else if (query.isError) {
    const badText =
      query.error instanceof ApiError &&
      query.error.status === 422 &&
      errorDetails(query.error).some((d) => d.code === "invalid_characters");
    body = (
      <div role="alert" className="flex flex-col items-start gap-2">
        <p className="text-destructive">
          {badText ? INVALID_CHARACTERS_MESSAGE : "We couldn't load your contacts."}
        </p>
        <Button
          type="button"
          variant="outline"
          onClick={() => {
            void query.refetch();
          }}
        >
          Try again
        </Button>
      </div>
    );
  } else if (contacts.length === 0) {
    body = filtered ? (
      <EmptyState icon={SearchXIcon} title="No contacts match">
        Try a different name, company, email or phone number, or clear the type filter.
      </EmptyState>
    ) : (
      <EmptyState
        icon={ContactIcon}
        title="No contacts yet"
        action={
          <Button asChild>
            <Link to="/contacts/new">Add your first contact</Link>
          </Button>
        }
      >
        Keep your clients, subcontractors and vendors in one place.
      </EmptyState>
    );
  } else {
    body = (
      <>
        <ContactList contacts={contacts} />
        <LoadMoreButton
          hasNextPage={query.hasNextPage}
          isFetchingNextPage={query.isFetchingNextPage}
          onLoadMore={() => {
            void query.fetchNextPage();
          }}
        />
      </>
    );
  }

  return (
    <div className="flex max-w-5xl flex-col gap-4">
      <div className="sticky top-0 z-10 flex items-center justify-between gap-3 bg-background py-2">
        <h1 className="text-2xl font-semibold">Contacts</h1>
        <Button asChild>
          <Link to="/contacts/new">
            <PlusIcon aria-hidden="true" />
            Add contact
          </Link>
        </Button>
      </div>
      <div className="grid gap-3 sm:grid-cols-[1fr_12rem]">
        <div className="flex flex-col gap-2">
          <Label htmlFor={searchId}>Search contacts</Label>
          <Input
            id={searchId}
            type="search"
            inputMode="search"
            autoComplete="off"
            placeholder="Name, company, email or phone"
            maxLength={100}
            value={text}
            onChange={(e) => {
              setText(e.target.value);
            }}
          />
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor={typeId}>Type</Label>
          <select
            id={typeId}
            className={selectClass}
            value={filters.type}
            onChange={(e) => {
              void navigate({
                to: "/contacts",
                search: {
                  q: filters.q || undefined,
                  type: e.target.value || undefined,
                },
                replace: true,
              });
            }}
          >
            <option value="">All types</option>
            {CONTACT_TYPES.map((type) => (
              <option key={type} value={type}>
                {CONTACT_TYPE_LABELS[type]}
              </option>
            ))}
          </select>
        </div>
      </div>
      {body}
    </div>
  );
}
