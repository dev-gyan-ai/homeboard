import { useEffect, useId, useRef, useState } from "react";
import { SlidersHorizontalIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { TeamMemberSelect } from "@/features/team/TeamMemberSelect";
import { cn } from "@/lib/utils";
import { DEFAULT_LEAD_FILTERS, hasActiveFilters, type LeadListFilters } from "./filters";
import {
  LEAD_SOURCES,
  LEAD_SOURCE_LABELS,
  LEAD_STATUSES,
  LEAD_STATUS_LABELS,
  PROJECT_TYPES,
  PROJECT_TYPE_LABELS,
  type LeadSort,
} from "./options";

export const SEARCH_DEBOUNCE_MS = 250;

export const selectClass =
  "h-11 w-full min-w-0 rounded-md border border-input bg-background px-3 text-base shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive md:text-sm";

const SORT_OPTIONS: { value: string; label: string; sort: LeadSort; order: "asc" | "desc" }[] = [
  { value: "created_at:desc", label: "Newest first", sort: "created_at", order: "desc" },
  { value: "created_at:asc", label: "Oldest first", sort: "created_at", order: "asc" },
  {
    value: "estimated_value:desc",
    label: "Highest estimated value",
    sort: "estimated_value",
    order: "desc",
  },
  {
    value: "estimated_value:asc",
    label: "Lowest estimated value",
    sort: "estimated_value",
    order: "asc",
  },
  {
    value: "projected_sale_date:asc",
    label: "Projected sale date, soonest",
    sort: "projected_sale_date",
    order: "asc",
  },
  {
    value: "projected_sale_date:desc",
    label: "Projected sale date, latest",
    sort: "projected_sale_date",
    order: "desc",
  },
];

function activeCount(filters: LeadListFilters): number {
  return (
    (filters.statuses.length > 0 ? 1 : 0) +
    (filters.source ? 1 : 0) +
    (filters.salespersonId ? 1 : 0) +
    (filters.projectType ? 1 : 0) +
    (filters.possibleSpam ? 1 : 0)
  );
}

/**
 * Search, filters and sort for the lead list (S1-003 AC4, AC11). The parent keeps them in the
 * URL. The search box is debounced 250 ms; below `md` the filters sit behind a "Filters" toggle.
 */
export function LeadFilters({
  filters,
  onChange,
}: {
  filters: LeadListFilters;
  onChange: (next: LeadListFilters) => void;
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

  // The latest filters and callback, so re-renders while typing don't restart the debounce.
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

  function toggleStatus(status: (typeof LEAD_STATUSES)[number], checked: boolean) {
    const next = checked
      ? LEAD_STATUSES.filter((s) => s === status || filters.statuses.includes(s))
      : filters.statuses.filter((s) => s !== status);
    onChange({ ...filters, statuses: next });
  }

  return (
    <div className="flex min-w-0 flex-col gap-3">
      <div className="flex items-end gap-2">
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <Label htmlFor={`${id}-q`}>Search leads</Label>
          <Input
            id={`${id}-q`}
            type="search"
            inputMode="search"
            autoComplete="off"
            placeholder="Title, contact, email or address"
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
          <div className="grid grid-cols-2 gap-x-3 sm:grid-cols-3 lg:grid-cols-6">
            {LEAD_STATUSES.map((status) => {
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
                    {LEAD_STATUS_LABELS[status]}
                  </Label>
                </div>
              );
            })}
          </div>
        </fieldset>

        <div className="grid min-w-0 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="flex min-w-0 flex-col gap-2">
            <Label htmlFor={`${id}-source`}>Source</Label>
            <select
              id={`${id}-source`}
              className={selectClass}
              value={filters.source}
              onChange={(e) => {
                const value = LEAD_SOURCES.find((s) => s === e.target.value) ?? "";
                onChange({ ...filters, source: value });
              }}
            >
              <option value="">Any source</option>
              {LEAD_SOURCES.map((source) => (
                <option key={source} value={source}>
                  {LEAD_SOURCE_LABELS[source]}
                </option>
              ))}
            </select>
          </div>
          <div className="min-w-0">
            <TeamMemberSelect
              id={`${id}-salesperson`}
              label="Salesperson"
              allowEmpty
              emptyLabel="Anyone"
              value={filters.salespersonId || null}
              onChange={(userId) => {
                onChange({ ...filters, salespersonId: userId ?? "" });
              }}
            />
          </div>
          <div className="flex min-w-0 flex-col gap-2">
            <Label htmlFor={`${id}-type`}>Project type</Label>
            <select
              id={`${id}-type`}
              className={selectClass}
              value={filters.projectType}
              onChange={(e) => {
                const value = PROJECT_TYPES.find((t) => t === e.target.value) ?? "";
                onChange({ ...filters, projectType: value });
              }}
            >
              <option value="">Any type</option>
              {PROJECT_TYPES.map((type) => (
                <option key={type} value={type}>
                  {PROJECT_TYPE_LABELS[type]}
                </option>
              ))}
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

        <div className="flex min-h-11 items-center gap-2">
          <Checkbox
            id={`${id}-spam`}
            checked={filters.possibleSpam}
            onCheckedChange={(checked) => {
              onChange({ ...filters, possibleSpam: checked === true });
            }}
          />
          <Label
            htmlFor={`${id}-spam`}
            className="flex min-h-11 flex-1 cursor-pointer items-center font-normal"
          >
            Show possible spam only
          </Label>
        </div>

        {hasActiveFilters(filters) ? (
          <Button
            type="button"
            variant="ghost"
            className="h-11 self-start"
            onClick={() => {
              setText("");
              onChange({ ...DEFAULT_LEAD_FILTERS, sort: filters.sort, order: filters.order });
            }}
          >
            Clear filters
          </Button>
        ) : null}
      </div>
    </div>
  );
}
