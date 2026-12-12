import { useId, type ReactNode } from "react";
import { CheckIcon } from "lucide-react";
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

/**
 * The shell shared by the team and client pickers (AC10): a sheet that fills the screen below
 * `md` and is dialog-sized above it, a search box, a scrolling list and a sticky "Done" button.
 */
export function PickerSheet({
  open,
  onOpenChange,
  title,
  description,
  searchLabel,
  search,
  onSearchChange,
  onDone,
  doneLabel = "Done",
  pending = false,
  children,
  footer,
  hideSearch = false,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: string;
  searchLabel: string;
  search: string;
  onSearchChange: (value: string) => void;
  onDone: () => void;
  doneLabel?: string;
  pending?: boolean;
  children: ReactNode;
  footer?: ReactNode;
  hideSearch?: boolean;
}) {
  const searchId = useId();
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent
        side="right"
        className="w-full max-w-none gap-3 p-0 sm:max-w-none md:inset-y-6 md:right-6 md:h-auto md:max-h-[calc(100vh-3rem)] md:w-[28rem] md:rounded-lg md:border"
      >
        <SheetHeader className="px-4 pt-4 pr-14">
          <SheetTitle>{title}</SheetTitle>
          <SheetDescription>{description}</SheetDescription>
        </SheetHeader>
        {hideSearch ? null : (
          <div className="flex flex-col gap-2 px-4">
            <Label htmlFor={searchId}>{searchLabel}</Label>
            <Input
              id={searchId}
              type="search"
              autoComplete="off"
              maxLength={100}
              value={search}
              onChange={(e) => {
                onSearchChange(e.target.value);
              }}
            />
          </div>
        )}
        <div className="min-h-0 flex-1 overflow-y-auto px-4">{children}</div>
        <div className="sticky bottom-0 flex flex-col gap-2 border-t bg-background p-4">
          {footer}
          <Button type="button" className="h-11 w-full" disabled={pending} onClick={onDone}>
            {pending ? "Saving…" : doneLabel}
          </Button>
        </div>
      </SheetContent>
    </Sheet>
  );
}

/** One 44 px row with a checkmark; `locked` rows (already on the project) can't be toggled. */
export function PickerRow({
  checked,
  locked = false,
  onToggle,
  primary,
  secondary,
}: {
  checked: boolean;
  locked?: boolean;
  onToggle: () => void;
  primary: string;
  secondary?: string | undefined;
}) {
  return (
    <li>
      <button
        type="button"
        role="checkbox"
        aria-checked={checked}
        aria-disabled={locked || undefined}
        className={cn(
          "flex min-h-11 w-full items-center gap-3 rounded-md px-2 py-1 text-left text-sm hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none",
          locked && "cursor-default opacity-70 hover:bg-transparent",
        )}
        onClick={() => {
          if (!locked) onToggle();
        }}
      >
        <span
          aria-hidden="true"
          className={cn(
            "inline-flex size-5 shrink-0 items-center justify-center rounded border",
            checked && "border-primary bg-primary text-primary-foreground",
          )}
        >
          {checked ? <CheckIcon className="size-4" /> : null}
        </span>
        <span className="flex min-w-0 flex-col">
          <span className="font-medium [overflow-wrap:anywhere]">{primary}</span>
          {secondary ? (
            <span className="text-muted-foreground [overflow-wrap:anywhere]">{secondary}</span>
          ) : null}
        </span>
      </button>
    </li>
  );
}
