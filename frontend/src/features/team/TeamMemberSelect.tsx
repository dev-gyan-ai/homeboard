import { useId } from "react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { roleLabel } from "@/features/orgs/permissions";
import { useTeamMembers } from "./useTeamMembers";

const selectClass =
  "h-11 w-full min-w-0 rounded-md border border-input bg-background px-3 text-base shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:cursor-not-allowed disabled:opacity-50 aria-invalid:border-destructive md:text-sm";

/**
 * Pick a teammate by name (S1-001): a native `<select>` whose value is the teammate's `user_id`.
 * Used by the lead salesperson, follow-up assignee and project team pickers. A stored user who
 * is no longer on the team stays selected as "Former teammate", so saving never drops it.
 */
export function TeamMemberSelect({
  value,
  onChange,
  label,
  allowEmpty = false,
  emptyLabel = "No one",
  id,
  error,
  disabled = false,
}: {
  value: string | null;
  onChange: (userId: string | null) => void;
  label: string;
  allowEmpty?: boolean;
  emptyLabel?: string;
  id?: string;
  error?: string | undefined;
  disabled?: boolean;
}) {
  const generatedId = useId();
  const selectId = id ?? generatedId;
  const statusId = `${selectId}-status`;
  const errorId = `${selectId}-error`;
  const team = useTeamMembers();
  const members = team.data ?? [];
  const known = value !== null && members.some((m) => m.user_id === value);
  const describedBy = [error ? errorId : null, team.isError ? statusId : null]
    .filter(Boolean)
    .join(" ");

  return (
    <div className="flex flex-col gap-2">
      <Label htmlFor={selectId}>{label}</Label>
      <select
        id={selectId}
        className={selectClass}
        value={value ?? ""}
        disabled={disabled || team.isPending || team.isError}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy || undefined}
        aria-busy={team.isPending}
        onChange={(e) => {
          onChange(e.target.value === "" ? null : e.target.value);
        }}
      >
        {team.isPending ? <option value={value ?? ""}>Loading team…</option> : null}
        {!team.isPending && (allowEmpty || value === null) ? (
          <option value="" disabled={!allowEmpty}>
            {allowEmpty ? emptyLabel : "Choose a teammate"}
          </option>
        ) : null}
        {!team.isPending && value !== null && !known ? (
          <option value={value}>Former teammate</option>
        ) : null}
        {members.map((member) => (
          <option key={member.user_id} value={member.user_id}>
            {`${member.name} (${roleLabel(member.role)})`}
          </option>
        ))}
      </select>
      {team.isError ? (
        <div id={statusId} role="alert" className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-destructive">We couldn&apos;t load your team.</span>
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              void team.refetch();
            }}
          >
            Try again
          </Button>
        </div>
      ) : null}
      {team.isSuccess && members.length === 0 ? (
        <p className="text-sm text-muted-foreground">No teammates yet.</p>
      ) : null}
      {error ? (
        <p id={errorId} className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}
