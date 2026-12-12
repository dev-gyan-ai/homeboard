import { useState } from "react";
import { toast } from "sonner";
import { roleLabel } from "@/features/orgs/permissions";
import { useTeamMembers } from "@/features/team/useTeamMembers";
import { peopleErrorMessage, useAddTeamMembers } from "./api";
import { PickerRow, PickerSheet } from "./PickerSheet";

/**
 * Pick teammates for a project (AC1, AC10). Searches the organization's team locally; people
 * already on the project show as checked and can't be toggled here. "Done" sends one request
 * with everyone newly picked (or just closes when nobody was).
 */
export function TeamPickerSheet({
  projectId,
  onTeam,
  open,
  onOpenChange,
}: {
  projectId: string;
  onTeam: ReadonlySet<string>;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const team = useTeamMembers();
  const add = useAddTeamMembers(projectId);
  const [search, setSearch] = useState("");
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set());

  function close() {
    setSearch("");
    setPicked(new Set());
    onOpenChange(false);
  }

  function done() {
    if (picked.size === 0) {
      close();
      return;
    }
    add.mutate([...picked], {
      onSuccess: close,
      onError: (err) => {
        toast.error(peopleErrorMessage(err));
      },
    });
  }

  const needle = search.trim().toLocaleLowerCase();
  const members = (team.data ?? []).filter((m) => m.name.toLocaleLowerCase().includes(needle));

  let body;
  if (team.isPending) body = <p className="py-3 text-sm text-muted-foreground">Loading team…</p>;
  else if (team.isError) {
    body = (
      <p role="alert" className="py-3 text-sm text-destructive">
        We couldn&apos;t load your team.
      </p>
    );
  } else if (members.length === 0) {
    body = <p className="py-3 text-sm text-muted-foreground">No teammates match your search.</p>;
  } else {
    body = (
      <ul aria-label="Teammates" className="flex flex-col gap-1 pb-2">
        {members.map((member) => {
          const already = onTeam.has(member.user_id);
          return (
            <PickerRow
              key={member.user_id}
              checked={already || picked.has(member.user_id)}
              locked={already}
              primary={member.name}
              secondary={
                already ? `${roleLabel(member.role)} · On this project` : roleLabel(member.role)
              }
              onToggle={() => {
                setPicked((current) => {
                  const next = new Set(current);
                  if (next.has(member.user_id)) next.delete(member.user_id);
                  else next.add(member.user_id);
                  return next;
                });
              }}
            />
          );
        })}
      </ul>
    );
  }

  return (
    <PickerSheet
      open={open}
      onOpenChange={(next) => {
        if (!next) close();
        else onOpenChange(true);
      }}
      title="Add teammates"
      description="Teammates on a project can see it, including Field users."
      searchLabel="Search teammates"
      search={search}
      onSearchChange={setSearch}
      onDone={done}
      doneLabel={picked.size > 0 ? `Done (add ${String(picked.size)})` : "Done"}
      pending={add.isPending}
    >
      {body}
    </PickerSheet>
  );
}
