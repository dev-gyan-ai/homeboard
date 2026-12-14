import { useEffect, useState } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { useNavigate, useRouteContext } from "@tanstack/react-router";
import { ApiError, errorDetails } from "@/api/errors";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { LoadMoreButton } from "@/components/LoadMoreButton";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { formatMoney } from "@/lib/money";
import { flattenPages } from "@/lib/pagination";
import type { EstimateOwner } from "../header/queries";
import { templateErrorMessage, templatesInfiniteQuery, useStartFromTemplate } from "./queries";
import { startNameSchema } from "./schema";
import type { Template } from "./types";

function useDebounced(value: string, ms: number): string {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebounced(value);
    }, ms);
    return () => {
      clearTimeout(timer);
    };
  }, [value, ms]);
  return debounced;
}

function lineCountLabel(count: number): string {
  return `${String(count)} ${count === 1 ? "line" : "lines"}`;
}

/**
 * Pick a template and create a v1 Draft estimate on a lead or project (AC3, AC10). Full screen
 * below `md`. Tap 1 opens it, tap 2 picks a card, tap 3 creates; the name is prefilled.
 */
export function StartFromTemplateSheet({
  owner,
  open,
  onOpenChange,
}: {
  owner: EstimateOwner;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const { orgId } = useRouteContext({ from: "/_builder" });
  const navigate = useNavigate();
  const start = useStartFromTemplate();
  const [search, setSearch] = useState("");
  const q = useDebounced(search.trim(), 250);
  const [picked, setPicked] = useState<Template | null>(null);
  const [name, setName] = useState("");
  const [nameError, setNameError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const query = useInfiniteQuery({ ...templatesInfiniteQuery(orgId, q), enabled: open });
  const templates = flattenPages(query.data);

  function reset() {
    setSearch("");
    setPicked(null);
    setName("");
    setNameError(null);
    setFormError(null);
  }

  function pick(template: Template) {
    setPicked(template);
    setName(template.name);
    setNameError(null);
    setFormError(null);
  }

  async function create() {
    if (!picked) return;
    const parsed = startNameSchema.safeParse(name);
    if (!parsed.success) {
      setNameError(parsed.error.issues[0]?.message ?? "Enter a name for this estimate");
      return;
    }
    setNameError(null);
    setFormError(null);
    try {
      const estimate = await start.mutateAsync({
        templateId: picked.id,
        owner,
        name: parsed.data,
      });
      onOpenChange(false);
      reset();
      await navigate({ to: "/estimates/$estimateId", params: { estimateId: estimate.id } });
    } catch (err) {
      const nameDetail =
        err instanceof ApiError
          ? errorDetails(err).find((d) => d.field?.replace(/^body\./, "") === "name")
          : undefined;
      if (nameDetail) {
        setNameError(
          nameDetail.code === "template_name_taken" ? "Use a different name." : "Check this name.",
        );
        return;
      }
      setFormError(templateErrorMessage(err, "We couldn't create the estimate. Please try again."));
    }
  }

  let list;
  if (query.isPending) {
    list = (
      <div role="status" aria-label="Loading templates" className="flex flex-col gap-2">
        <Skeleton className="h-16 w-full" />
        <Skeleton className="h-16 w-full" />
      </div>
    );
  } else if (query.isError) {
    list = (
      <div role="alert" className="flex flex-col items-start gap-2 text-sm">
        <p>We couldn&apos;t load the templates.</p>
        <Button
          type="button"
          variant="outline"
          className="min-h-11"
          onClick={() => void query.refetch()}
        >
          Try again
        </Button>
      </div>
    );
  } else if (templates.length === 0) {
    list = (
      <p className="text-sm text-muted-foreground">
        {q
          ? "No templates match your search."
          : "No templates yet. Save an estimate as a template to reuse it."}
      </p>
    );
  } else {
    list = (
      <>
        <ul aria-label="Templates" className="flex flex-col gap-2">
          {templates.map((template) => (
            <li key={template.id}>
              <button
                type="button"
                onClick={() => {
                  pick(template);
                }}
                className="flex min-h-11 w-full min-w-0 flex-col gap-1 rounded-lg border p-3 text-left hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
              >
                <span className="font-medium [overflow-wrap:anywhere]">{template.name}</span>
                {template.description ? (
                  <span className="text-sm text-muted-foreground [overflow-wrap:anywhere]">
                    {template.description}
                  </span>
                ) : null}
                <span className="text-sm text-muted-foreground">
                  {`${lineCountLabel(template.line_count)} · `}
                  <span className="tabular-nums">{formatMoney(template.grand_total)}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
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
    <Sheet
      open={open}
      onOpenChange={(next) => {
        if (!next) reset();
        onOpenChange(next);
      }}
    >
      <SheetContent
        side="right"
        className="max-md:w-full max-md:max-w-none md:max-w-md overflow-y-auto"
      >
        <SheetHeader>
          <SheetTitle>Start from template</SheetTitle>
          <SheetDescription>
            Creates a new Draft estimate with the template&apos;s groups and lines.
          </SheetDescription>
        </SheetHeader>
        {picked ? (
          <div className="flex flex-col gap-4" data-testid="start-confirm">
            <p className="text-sm">
              Template: <strong className="[overflow-wrap:anywhere]">{picked.name}</strong>
            </p>
            <div className="flex flex-col gap-2">
              <Label htmlFor="start-estimate-name">Estimate name</Label>
              <Input
                id="start-estimate-name"
                autoComplete="off"
                value={name}
                aria-invalid={nameError ? true : undefined}
                aria-describedby={nameError ? "start-estimate-name-error" : undefined}
                onChange={(event) => {
                  setName(event.target.value);
                }}
              />
              {nameError ? (
                <p id="start-estimate-name-error" className="text-sm text-destructive">
                  {nameError}
                </p>
              ) : null}
            </div>
            {formError ? (
              <Alert variant="destructive">
                <AlertDescription>{formError}</AlertDescription>
              </Alert>
            ) : null}
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                className="min-h-11"
                disabled={start.isPending}
                onClick={() => void create()}
              >
                {start.isPending ? "Creating…" : "Create estimate"}
              </Button>
              <Button
                type="button"
                variant="outline"
                className="min-h-11"
                disabled={start.isPending}
                onClick={() => {
                  setPicked(null);
                  setFormError(null);
                }}
              >
                Choose another
              </Button>
            </div>
          </div>
        ) : (
          <div className="flex min-w-0 flex-col gap-3">
            <div className="flex flex-col gap-2">
              <Label htmlFor="start-template-search">Search templates</Label>
              <Input
                id="start-template-search"
                type="search"
                autoComplete="off"
                value={search}
                onChange={(event) => {
                  setSearch(event.target.value);
                }}
              />
            </div>
            {list}
          </div>
        )}
      </SheetContent>
    </Sheet>
  );
}
