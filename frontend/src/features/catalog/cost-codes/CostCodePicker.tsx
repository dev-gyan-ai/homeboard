import { useId, useState } from "react";
import { ChevronDownIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { cn } from "@/lib/utils";
import { useCostCodes } from "./queries";
import { buildTree, filterTree, visibleRows } from "./tree";

export type CostCodePickerProps = {
  value: string | null;
  onChange: (id: string | null) => void;
  label: string;
  allowEmpty?: boolean;
  excludeIds?: ReadonlySet<string>;
  topLevelOnly?: boolean;
};

/**
 * Pick one active cost code (reused by items, estimate lines, templates and change orders).
 * A button shows `code name`; it opens a full-screen sheet below `md` with a sticky search box
 * and 44 px rows. An archived current value stays selected and is marked "Archived".
 */
export function CostCodePicker({
  value,
  onChange,
  label,
  allowEmpty = false,
  excludeIds,
  topLevelOnly = false,
}: CostCodePickerProps) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const active = useCostCodes(false);
  const inActive = value !== null && (active.data?.some((c) => c.id === value) ?? false);
  // Only look at archived codes when the current value isn't an active one.
  const withArchived = useCostCodes(true, value !== null && active.isSuccess && !inActive);
  const current =
    value === null
      ? undefined
      : (active.data?.find((c) => c.id === value) ??
        withArchived.data?.find((c) => c.id === value));

  const rows = visibleRows(
    filterTree(buildTree(active.data ?? []), query).nodes,
    () => true,
  ).filter(
    (node) => !excludeIds?.has(node.code.id) && (!topLevelOnly || node.code.parent_id === null),
  );

  const buttonText = current ? `${current.code} ${current.name}` : value ? "Cost code" : "None";

  function pick(next: string | null) {
    onChange(next);
    setOpen(false);
    setQuery("");
  }

  return (
    <div className="flex flex-col gap-2">
      <Label id={`${id}-label`} htmlFor={id}>
        {label}
      </Label>
      <Button
        id={id}
        type="button"
        variant="outline"
        className="min-h-11 w-full justify-between text-left font-normal"
        aria-haspopup="dialog"
        aria-label={`${label}: ${buttonText}`}
        onClick={() => {
          setOpen(true);
        }}
      >
        <span className="min-w-0 [overflow-wrap:anywhere]">{buttonText}</span>
        <ChevronDownIcon aria-hidden="true" className="size-4 shrink-0" />
      </Button>
      {current?.archived ? (
        <p className="text-sm text-muted-foreground">This cost code is archived.</p>
      ) : null}
      <Sheet
        open={open}
        onOpenChange={(next) => {
          setOpen(next);
          if (!next) setQuery("");
        }}
      >
        <SheetContent side="right" className="w-full max-w-none md:max-w-md">
          <SheetHeader>
            <SheetTitle>{label}</SheetTitle>
            <SheetDescription className="sr-only">Choose a cost code.</SheetDescription>
          </SheetHeader>
          <div className="sticky top-0 bg-background">
            <Label htmlFor={`${id}-search`} className="sr-only">
              Search cost codes
            </Label>
            <Input
              id={`${id}-search`}
              type="search"
              placeholder="Search by code or name"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
              }}
              className="min-h-11"
            />
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto">
            {active.isPending ? (
              <p className="p-3 text-sm text-muted-foreground">Loading cost codes…</p>
            ) : active.isError ? (
              <p role="alert" className="p-3 text-sm text-destructive">
                We couldn&apos;t load the cost codes.
              </p>
            ) : (
              <ul aria-label="Cost codes" className="divide-y rounded-lg border">
                {allowEmpty ? (
                  <li>
                    <button
                      type="button"
                      onClick={() => {
                        pick(null);
                      }}
                      className="flex min-h-11 w-full items-center px-3 text-left text-sm text-muted-foreground hover:bg-accent"
                    >
                      None
                    </button>
                  </li>
                ) : null}
                {rows.map(({ code }) => (
                  <li key={code.id}>
                    <button
                      type="button"
                      aria-pressed={code.id === value}
                      onClick={() => {
                        pick(code.id);
                      }}
                      className={cn(
                        "flex min-h-11 w-full flex-wrap items-center gap-x-2 py-1 pr-3 text-left text-sm hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none",
                        code.id === value && "bg-accent font-medium",
                      )}
                      style={{ paddingLeft: `${String(0.75 + Math.min(code.depth - 1, 4))}rem` }}
                    >
                      <span className="font-mono">{code.code}</span>{" "}
                      <span className="min-w-0 [overflow-wrap:anywhere]">{code.name}</span>
                    </button>
                  </li>
                ))}
                {rows.length === 0 && !allowEmpty ? (
                  <li className="p-3 text-sm text-muted-foreground">No cost codes found.</li>
                ) : null}
              </ul>
            )}
          </div>
        </SheetContent>
      </Sheet>
    </div>
  );
}
