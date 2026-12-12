import { useId, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useRouteContext } from "@tanstack/react-router";
import { toast } from "sonner";
import { ApiError } from "@/api/errors";
import { Label } from "@/components/ui/label";
import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { orgKeys } from "@/features/orgs/queries";
import { useChangeProjectStatus } from "./api";
import { PROJECT_STATUSES, STATUS_LABELS, type Project, type ProjectStatus } from "./options";
import { ProjectStatusBadge } from "./ProjectStatusBadge";

const selectClass =
  "h-11 w-full min-w-0 rounded-md border border-input bg-background px-3 text-base shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:cursor-not-allowed disabled:opacity-50 md:w-56 md:text-sm";

function isStatus(value: string): value is ProjectStatus {
  return (PROJECT_STATUSES as readonly string[]).includes(value);
}

/**
 * The project's status (AC6): a select of the four statuses for `projects.manage`, a read-only
 * badge for everyone else. Reused by S1-010's dashboard.
 */
export function ProjectStatusControl({ project }: { project: Project }) {
  const canManage = usePermission(PERM.PROJECTS_MANAGE);
  const change = useChangeProjectStatus(project.id);
  const { orgId } = useRouteContext({ from: "/_builder" });
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const id = useId();
  const errorId = `${id}-error`;

  if (!canManage) {
    return (
      <div className="flex flex-col gap-1">
        <span className="text-sm font-medium">Status</span>
        <ProjectStatusBadge status={project.status} />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      <Label htmlFor={id}>Status</Label>
      <select
        id={id}
        className={selectClass}
        value={project.status}
        disabled={change.isPending}
        aria-busy={change.isPending}
        aria-describedby={error ? errorId : undefined}
        onChange={(e) => {
          const next = e.target.value;
          if (!isStatus(next) || next === project.status) return;
          setError(null);
          change.mutate(next, {
            onSuccess: (saved) => {
              toast.success(`Status changed to ${STATUS_LABELS[saved.status]}.`);
            },
            onError: (err) => {
              if (err instanceof ApiError && err.status === 403) {
                setError("You don't have permission to change the status.");
                void queryClient.invalidateQueries({ queryKey: orgKeys.current(orgId) });
              } else if (err instanceof ApiError && err.status === 404) {
                setError("This project no longer exists. It may have been archived.");
              } else {
                setError("We couldn't change the status. Please try again.");
              }
            },
          });
        }}
      >
        {PROJECT_STATUSES.map((status) => (
          <option key={status} value={status}>
            {STATUS_LABELS[status]}
          </option>
        ))}
      </select>
      {error ? (
        <p id={errorId} role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </div>
  );
}
