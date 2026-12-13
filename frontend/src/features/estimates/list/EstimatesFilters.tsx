import { useEffect, useId, useRef, useState } from "react";
import { SlidersHorizontalIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SEARCH_DEBOUNCE_MS, selectClass } from "@/features/leads/LeadFilters";
import { cn } from "@/lib/utils";
import { ESTIMATE_STATUS_LABELS } from "../header/status";
import {
  DEFAULT_STATUSES,
  LIST_STATUSES,
  type EstimateListFilters,
  type EstimateSort,
} from "./filters";

const SORT_OPTIONS: { value: string; label: string; sort: EstimateSort; order: "asc" | "desc" }[] =
  [
    { value: "updated_at:desc", label: "Recently updated", sort: "updated_at", order: "desc" },
    { value: "updated_at:asc", label: "Least recently updated", sort: "updated_at", order: "asc" },
    { value: "name:asc", label: "Name, A to Z", sort: "name", order: "asc" },
    { value: "name:desc", label: "Name, Z to A", sort: "name", order: "desc" },
    { value: "grand_total:desc", label: "Highest total", sort: "grand_total", order: "desc" },
    { value: "grand_total:asc", label: "Lowest total", sort: "grand_total", order: "asc" },
  ];

function activeCount(filters: EstimateListFilters): number {
  const statusChanged =
    filters.statuses.length !== DEFAULT_STATUSES.length ||
    !DEFAULT_STATUSES.every((s) => filters.statuses.includes(s));
  return (statusChanged ? 1 : 0) + (filters.ownerType ? 1 : 0);
}

/**
 * Search, status, owner type and sort for the estimates list (S2-013 AC2). The parent keeps them
 * in the URL. The search box is debounced 250 ms; below `md` the filters sit behind a toggle.
 */
export function EstimatesFilters({
  filters,
  onChange,
}: {
  filters: EstimateListFilters;
  onChange: (next: EstimateListFilters) => void;
}) {
  const id = useId();
  const panelId = `${id}-panel`;
  const [open, setOpen] = useState(false);
  const [text, setText] = useState(filters.q);
  const [lastQ, setLastQ] = useState(filters.q);

  // The URL changed from outside (Clear filters, back button): show its search text.
  if (filters.q !== lastQ) {
    setLastQ(filters.q);
    setText(filters.q);
  }

  const latest = useRef({ filters, onChange });
  useEffect(() => {
    latest.current = { filters, onChange };
  });

  useEffect(() => {
    const trimmed = text.trim();
    if (trimmed === filters.q) return;
    const timer = setTimeout(() => {
      const { filters: current, onChange: notify } = latest.current;
      notify({ ...current, q: trimmed });
    }, SEARCH_DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [text, filters.q]);

  const count = activeCount(filters);

  function toggleStatus(status: (typeof LIST_STATUSES)[number], checked: boolean) {
    const next = checked
      ? LIST_STATUSES.filter((s) => s === status || filters.statuses.includes(s))
      : filters.statuses.filter((s) => s !== status);
    // At least one status stays selected (an empty set would mean "anything").
    if (next.length === 0) return;
    onChange({ ...filters, statuses: [...next] });
  }

  return (
    <div className="flex min-w-0 flex-col gap-3">
      <div className="flex items-end gap-2">
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <Label htmlFor={`${id}-q`}>Search estimates</Label>
          <Input
            id={`${id}-q`}
            type="search"
            inputMode="search"
            autoComplete="off"
            placeholder="Estimate, lead or project name"
            maxLength={100}
            value={text}
            onChange={(e) => {
              setText(e.target.value);
            }}
          />
        </div>
        <Button
          type="button"
          variant="outline"
          className="h-11 shrink-0 md:hidden"
          aria-expanded={open}
          aria-controls={panelId}
          onClick={() => {
            setOpen((v) => !v);
          }}
        >
          <SlidersHorizontalIcon aria-hidden="true" />
          {count > 0 ? `Filters (${String(count)})` : "Filters"}
        </Button>
      </div>

      <div
        id={panelId}
        className={cn(
          "min-w-0 flex-col gap-4 rounded-xl border p-3 md:flex md:rounded-none md:border-0 md:p-0",
          open ? "flex" : "hidden",
        )}
      >
        <fieldset className="flex min-w-0 flex-col gap-1">
          <legend className="mb-1 text-sm font-medium">Status</legend>
          <div className="grid grid-cols-2 gap-x-3 sm:grid-cols-4">
            {LIST_STATUSES.map((status) => {
              const checkboxId = `${id}-status-${status}`;
              return (
                <div key={status} className="flex min-h-11 items-center gap-2">
                  <Checkbox
                    id={checkboxId}
                    checked={filters.statuses.includes(status)}
                    onCheckedChange={(checked) => {
                      toggleStatus(status, checked === true);
                    }}
                  />
                  <Label
                    htmlFor={checkboxId}
                    className="flex min-h-11 flex-1 cursor-pointer items-center font-normal"
                  >
                    {ESTIMATE_STATUS_LABELS[status]}
                  </Label>
                </div>
              );
            })}
          </div>
        </fieldset>

        <div className="grid min-w-0 gap-3 sm:grid-cols-2">
          <div className="flex min-w-0 flex-col gap-2">
            <Label htmlFor={`${id}-owner`}>Belongs to</Label>
            <select
              id={`${id}-owner`}
              className={selectClass}
              value={filters.ownerType}
              onChange={(e) => {
                const value = e.target.value;
                onChange({
                  ...filters,
                  ownerType: value === "lead" || value === "project" ? value : "",
                });
              }}
            >
              <option value="">Leads and projects</option>
              <option value="lead">Leads</option>
              <option value="project">Projects</option>
            </select>
          </div>
          <div className="flex min-w-0 flex-col gap-2">
            <Label htmlFor={`${id}-sort`}>Sort by</Label>
            <select
              id={`${id}-sort`}
              className={selectClass}
              value={`${filters.sort}:${filters.order}`}
              onChange={(e) => {
                const option = SORT_OPTIONS.find((o) => o.value === e.target.value);
                if (option) onChange({ ...filters, sort: option.sort, order: option.order });
              }}
            >
              {SORT_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>
    </div>
  );
}
