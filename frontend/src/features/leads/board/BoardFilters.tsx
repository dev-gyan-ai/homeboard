import { useId } from "react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { TeamMemberSelect } from "@/features/team/TeamMemberSelect";
import { selectClass } from "../LeadFilters";
import { LEAD_SOURCES, LEAD_SOURCE_LABELS, PROJECT_TYPES, PROJECT_TYPE_LABELS } from "../options";
import { EMPTY_BOARD_FILTERS, type BoardFilters as Filters } from "./boardQueries";

/** The board's filters (S1-004 AC6): salesperson, source and project type. */
export function BoardFilters({
  filters,
  onChange,
}: {
  filters: Filters;
  onChange: (next: Filters) => void;
}) {
  const id = useId();
  const active = filters.salespersonId || filters.source || filters.projectType;
  return (
    <div className="grid min-w-0 gap-3 sm:grid-cols-2 lg:grid-cols-4">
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
        <Label htmlFor={`${id}-source`}>Source</Label>
        <select
          id={`${id}-source`}
          className={selectClass}
          value={filters.source}
          onChange={(e) => {
            onChange({ ...filters, source: LEAD_SOURCES.find((s) => s === e.target.value) ?? "" });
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
      <div className="flex min-w-0 flex-col gap-2">
        <Label htmlFor={`${id}-type`}>Project type</Label>
        <select
          id={`${id}-type`}
          className={selectClass}
          value={filters.projectType}
          onChange={(e) => {
            onChange({
              ...filters,
              projectType: PROJECT_TYPES.find((t) => t === e.target.value) ?? "",
            });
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
      {active ? (
        <div className="flex items-end">
          <Button
            type="button"
            variant="ghost"
            className="h-11"
            onClick={() => {
              onChange(EMPTY_BOARD_FILTERS);
            }}
          >
            Clear filters
          </Button>
        </div>
      ) : null}
    </div>
  );
}
