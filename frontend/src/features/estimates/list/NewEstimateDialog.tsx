import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SEARCH_DEBOUNCE_MS } from "@/features/leads/LeadFilters";
import { cn } from "@/lib/utils";
import type { EstimateOwner } from "../header/queries";
import { CreateEstimateDialog } from "../owner/CreateEstimateDialog";
import { ownerMatchesQuery } from "./queries";

const KINDS: { value: EstimateOwner["type"]; label: string }[] = [
  { value: "lead", label: "Lead" },
  { value: "project", label: "Project" },
];

/**
 * "New estimate" from the organization list (S2-013 AC4): step 1 picks the lead or project (search
 * by name); step 2 is S2-005's create dialog for that owner, which opens the editor on success.
 */
export function NewEstimateDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const [kind, setKind] = useState<EstimateOwner["type"]>("lead");
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [owner, setOwner] = useState<EstimateOwner | null>(null);

  useEffect(() => {
    const trimmed = text.trim();
    if (trimmed === q) return;
    const timer = setTimeout(() => {
      setQ(trimmed);
    }, SEARCH_DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [text, q]);

  const matches = useQuery({
    ...ownerMatchesQuery(orgId, kind, q),
    enabled: open && owner === null,
  });

  function close(next: boolean) {
    if (!next) {
      setOwner(null);
      setText("");
      setQ("");
    }
    onOpenChange(next);
  }

  if (owner) {
    return (
      <CreateEstimateDialog
        owner={owner}
        open={open}
        onOpenChange={(next) => {
          if (!next) close(false);
        }}
      />
    );
  }

  const noun = kind === "lead" ? "lead" : "project";
  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="max-md:inset-0 max-md:h-dvh max-md:max-w-none max-md:translate-x-0 max-md:translate-y-0 max-md:content-start max-md:rounded-none">
        <DialogHeader>
          <DialogTitle>New estimate</DialogTitle>
          <DialogDescription>Choose the lead or project this estimate is for.</DialogDescription>
        </DialogHeader>
        <div className="flex min-w-0 flex-col gap-4">
          <div role="group" aria-label="Estimate for" className="grid grid-cols-2 gap-2">
            {KINDS.map((option) => (
              <Button
                key={option.value}
                type="button"
                variant={kind === option.value ? "default" : "outline"}
                className="min-h-11"
                aria-pressed={kind === option.value}
                onClick={() => {
                  setKind(option.value);
                }}
              >
                {option.label}
              </Button>
            ))}
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="new-estimate-owner-q">{`Search ${noun}s by name`}</Label>
            <Input
              id="new-estimate-owner-q"
              type="search"
              inputMode="search"
              autoComplete="off"
              maxLength={100}
              value={text}
              onChange={(e) => {
                setText(e.target.value);
              }}
            />
          </div>
          <div aria-live="polite" className="min-w-0">
            {matches.isPending ? (
              <p className="text-sm text-muted-foreground">Searching…</p>
            ) : matches.isError ? (
              <div role="alert" className="flex flex-col items-start gap-2 text-sm">
                <p>{`We couldn't search ${noun}s.`}</p>
                <Button
                  type="button"
                  variant="outline"
                  className="min-h-11"
                  onClick={() => void matches.refetch()}
                >
                  Try again
                </Button>
              </div>
            ) : matches.data.length === 0 ? (
              <p className="text-sm text-muted-foreground">{`No ${noun}s match.`}</p>
            ) : (
              <ul
                aria-label={`${kind === "lead" ? "Leads" : "Projects"} found`}
                className="flex flex-col gap-2"
              >
                {matches.data.map((match) => (
                  <li key={match.id}>
                    <button
                      type="button"
                      className={cn(
                        "flex min-h-11 w-full min-w-0 flex-col items-start rounded-lg border px-3 py-2 text-left hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none",
                      )}
                      onClick={() => {
                        setOwner({ type: kind, id: match.id });
                      }}
                    >
                      <span className="font-medium [overflow-wrap:anywhere]">{match.name}</span>
                      {match.detail ? (
                        <span className="text-sm text-muted-foreground [overflow-wrap:anywhere]">
                          {match.detail}
                        </span>
                      ) : null}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
        <DialogFooter>
          <Button
            type="button"
            variant="outline"
            className="min-h-11"
            onClick={() => {
              close(false);
            }}
          >
            Cancel
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
