import { Link } from "@tanstack/react-router";
import { ChevronDownIcon } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { usePermission } from "@/features/orgs/hooks";
import { PERM } from "@/features/orgs/perms";
import { ESTIMATE_STATUS_LABELS } from "../../header/status";
import type { Estimate } from "../../header/queries";
import {
  statusErrorMessage,
  useStatusAction,
  useVersions,
  type StatusAction,
} from "../../versions/queries";
import { StatusConfirmDialog } from "../../versions/StatusConfirmDialog";
import { VersionHistorySheet } from "../../versions/VersionHistorySheet";

type Confirm = "mark-accepted" | "new-version";

const CONFIRM_COPY: Record<Confirm, { title: string; description: string; label: string }> = {
  "mark-accepted": {
    title: "Mark this estimate as accepted?",
    description: "Accepting locks this estimate. Later changes go through change orders.",
    label: "Mark as accepted",
  },
  "new-version": {
    title: "Create a new version?",
    description:
      "This estimate becomes Superseded and read-only. You continue in a new Draft copy.",
    label: "Create new version",
  },
};

/**
 * Version bar of the estimate editor (S2-009): "v2 of 3 · Draft", a History button and, for
 * `estimates.manage` on the latest version, one Status menu with the allowed transitions.
 */
export function VersionBarSlot({ estimate }: { estimate: Estimate }): ReactNode {
  const canManage = usePermission(PERM.ESTIMATES_MANAGE);
  const canSeeMoney = usePermission(PERM.FINANCIALS_VIEW);
  const versions = useVersions(estimate.id, canSeeMoney);
  const { run, pending } = useStatusAction(estimate);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [confirm, setConfirm] = useState<Confirm | null>(null);
  const [error, setError] = useState<string | null>(null);

  const total = versions.data?.length;
  const label = total
    ? `v${String(estimate.version)} of ${String(total)}`
    : `v${String(estimate.version)}`;
  const latest = versions.data?.find((v) => v.is_latest);

  async function act(action: StatusAction) {
    setError(null);
    try {
      await run(action);
      setConfirm(null);
    } catch (err) {
      setError(statusErrorMessage(err, "We couldn't change the status. Please try again."));
    }
  }

  const status = estimate.status;
  const actions: { action: StatusAction; label: string; confirm?: Confirm }[] = [];
  if (canManage && estimate.is_latest) {
    if (status === "draft") actions.push({ action: "mark-sent", label: "Mark as sent" });
    if (status === "sent") {
      actions.push(
        { action: "mark-accepted", label: "Mark as accepted", confirm: "mark-accepted" },
        { action: "reopen", label: "Reopen as draft" },
        { action: "new-version", label: "Create new version", confirm: "new-version" },
      );
    }
  }
  const busy = pending !== null;

  return (
    <section aria-label="Versions" className="flex min-w-0 flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium" data-testid="version-label">
          {`${label} · ${ESTIMATE_STATUS_LABELS[status]}`}
        </span>
        {canSeeMoney ? (
          <Button
            type="button"
            variant="outline"
            className="min-h-11"
            onClick={() => {
              setHistoryOpen(true);
            }}
          >
            History
          </Button>
        ) : null}
        {actions.length > 0 ? (
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button type="button" variant="outline" className="min-h-11" disabled={busy}>
                {busy ? "Working…" : "Status"}
                <ChevronDownIcon aria-hidden="true" className="size-4" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start">
              {actions.map((a) => (
                <DropdownMenuItem
                  key={a.action}
                  onSelect={() => {
                    setError(null);
                    if (a.confirm) setConfirm(a.confirm);
                    else void act(a.action);
                  }}
                >
                  {a.label}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        ) : null}
      </div>
      {!estimate.is_latest ? (
        <p className="text-sm text-muted-foreground">
          {`Viewing v${String(estimate.version)} (${ESTIMATE_STATUS_LABELS[status]}). `}
          {latest ? (
            <Link
              to="/estimates/$estimateId"
              params={{ estimateId: latest.id }}
              className="inline-flex min-h-11 items-center font-medium underline"
            >
              Go to latest
            </Link>
          ) : null}
        </p>
      ) : null}
      {error && confirm === null ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
      {confirm ? (
        <StatusConfirmDialog
          open
          title={CONFIRM_COPY[confirm].title}
          description={CONFIRM_COPY[confirm].description}
          confirmLabel={CONFIRM_COPY[confirm].label}
          busy={busy}
          error={error}
          onOpenChange={(next) => {
            if (!next) {
              setConfirm(null);
              setError(null);
            }
          }}
          onConfirm={() => void act(confirm)}
        />
      ) : null}
      {canSeeMoney ? (
        <VersionHistorySheet
          estimateId={estimate.id}
          currentId={estimate.id}
          open={historyOpen}
          onOpenChange={setHistoryOpen}
        />
      ) : null}
    </section>
  );
}
