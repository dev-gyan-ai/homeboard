import { useEffect, useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { contactSearchQuery, type Contact } from "./queries";
import { CONTACT_TYPE_LABELS } from "./schemas";

/** What the picker hands back: an existing contact, or the typed name for the caller to create. */
export type ContactPickerValue =
  | { kind: "existing"; contact: Pick<Contact, "id" | "display_name" | "type" | "email"> }
  | { kind: "new"; name: string };

const DEBOUNCE_MS = 250;

/**
 * Search-and-pick a contact (S1-003, S1-009). Needs `contacts.manage` (it calls the contacts
 * list endpoint), so show it only to roles that hold it. "Create '<text>'" never calls the API:
 * the caller receives `{ kind: "new", name }` and creates the contact itself.
 */
export function ContactPicker({
  label,
  value,
  onChange,
}: {
  label: string;
  value: ContactPickerValue | null;
  onChange: (value: ContactPickerValue | null) => void;
}) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const id = useId();
  const listId = `${id}-list`;
  const [text, setText] = useState("");
  const [term, setTerm] = useState("");
  const [active, setActive] = useState(0);

  useEffect(() => {
    const timer = setTimeout(() => {
      setTerm(text.trim());
    }, DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [text]);

  const results = useQuery({ ...contactSearchQuery(orgId, term), enabled: term !== "" });

  if (value) {
    const name = value.kind === "existing" ? value.contact.display_name : value.name;
    return (
      <div className="flex flex-col gap-2">
        <span className="text-sm font-medium">{label}</span>
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex min-h-11 items-center rounded-md border bg-secondary px-3 text-sm">
            {name}
            {value.kind === "new" ? " (new)" : ""}
          </span>
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              setText("");
              setTerm("");
              onChange(null);
            }}
          >
            Change
          </Button>
        </div>
      </div>
    );
  }

  const contacts = term === "" ? [] : (results.data ?? []);
  const typed = text.trim();
  const options: ContactPickerValue[] = [
    ...contacts.map((contact): ContactPickerValue => ({ kind: "existing", contact })),
    ...(typed ? [{ kind: "new", name: typed } satisfies ContactPickerValue] : []),
  ];
  const activeIndex = Math.min(active, Math.max(options.length - 1, 0));

  function pick(option: ContactPickerValue | undefined) {
    if (option) onChange(option);
  }

  return (
    <div className="flex flex-col gap-2">
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        role="combobox"
        aria-expanded={options.length > 0}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={options.length > 0 ? `${id}-opt-${String(activeIndex)}` : undefined}
        autoComplete="off"
        maxLength={100}
        placeholder="Search by name, company, email or phone"
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          setActive(0);
        }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setActive(Math.min(activeIndex + 1, options.length - 1));
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive(Math.max(activeIndex - 1, 0));
          } else if (e.key === "Enter" && options.length > 0) {
            e.preventDefault();
            pick(options[activeIndex]);
          }
        }}
      />
      {results.isError ? (
        <p role="alert" className="text-sm text-destructive">
          We couldn&apos;t search your contacts.
        </p>
      ) : null}
      <ul
        id={listId}
        role="listbox"
        aria-label={`${label} results`}
        className="flex flex-col gap-1"
      >
        {options.map((option, index) => (
          <li key={option.kind === "existing" ? option.contact.id : "new"} role="presentation">
            <button
              type="button"
              id={`${id}-opt-${String(index)}`}
              role="option"
              aria-selected={index === activeIndex}
              className="flex min-h-11 w-full flex-col justify-center rounded-md border px-3 py-1 text-left text-sm hover:bg-accent aria-selected:bg-accent"
              onClick={() => {
                pick(option);
              }}
            >
              {option.kind === "existing" ? (
                <>
                  <span className="font-medium">{option.contact.display_name}</span>
                  <span className="text-muted-foreground">
                    {CONTACT_TYPE_LABELS[option.contact.type]}
                    {option.contact.email ? ` · ${option.contact.email}` : ""}
                  </span>
                </>
              ) : (
                <span className="font-medium">{`Create '${option.name}'`}</span>
              )}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
