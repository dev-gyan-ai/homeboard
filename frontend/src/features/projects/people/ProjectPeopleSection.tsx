import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { meQuery } from "@/features/auth/meQuery";
import { EmailLink, PhoneLink } from "@/features/contacts/ContactLinks";
import { usePermission } from "@/features/orgs/hooks";
import { roleLabel } from "@/features/orgs/permissions";
import { PROJECT_TEAM_HASH } from "@/features/orgs/soleManager";
import {
  peopleErrorMessage,
  useProjectPeople,
  useRemoveClient,
  useRemoveTeamMember,
  type ProjectClient,
  type ProjectTeamMember,
} from "./api";
import { ClientPickerSheet } from "./ClientPickerSheet";
import { TeamPickerSheet } from "./TeamPickerSheet";

export type ProjectPeopleSectionProps = { projectId: string };

function Block({
  title,
  headingId,
  action,
  children,
}: {
  title: string;
  headingId: string;
  action: ReactNode;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby={headingId} className="flex min-w-0 flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <h3 id={headingId} className="text-lg font-semibold">
          {title}
        </h3>
        {action}
      </div>
      {children}
    </section>
  );
}

function EmptyState({ title, hint, action }: { title: string; hint: string; action: ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-2 rounded-md border border-dashed p-4">
      <p className="font-medium">{title}</p>
      <p className="text-sm text-muted-foreground">{hint}</p>
      {action}
    </div>
  );
}

function TeamRow({
  member,
  onRemove,
  removing,
}: {
  member: ProjectTeamMember;
  onRemove: (() => void) | null;
  removing: boolean;
}) {
  return (
    <li className="flex min-h-11 items-center justify-between gap-2 border-b py-1 last:border-b-0">
      <span className="flex min-w-0 flex-col">
        <span className="font-medium [overflow-wrap:anywhere]">{member.name}</span>
        <span className="text-sm text-muted-foreground">
          {member.is_former_member || !member.role ? (
            <Badge variant="secondary">Former member</Badge>
          ) : (
            roleLabel(member.role)
          )}
        </span>
      </span>
      {onRemove ? (
        <Button
          type="button"
          variant="ghost"
          className="h-11 shrink-0"
          disabled={removing}
          aria-label={`Remove ${member.name} from the team`}
          onClick={onRemove}
        >
          Remove
        </Button>
      ) : null}
    </li>
  );
}

function ClientRow({
  client,
  onRemove,
  removing,
}: {
  client: ProjectClient;
  onRemove: (() => void) | null;
  removing: boolean;
}) {
  return (
    <li className="flex items-start justify-between gap-2 border-b py-1 last:border-b-0">
      <span className="flex min-w-0 flex-col">
        <span className="flex min-h-11 flex-wrap items-center gap-2">
          <span className="font-medium [overflow-wrap:anywhere]">{client.display_name}</span>
          {client.is_archived ? <Badge variant="secondary">Archived</Badge> : null}
        </span>
        {client.company && client.company !== client.display_name ? (
          <span className="text-sm text-muted-foreground [overflow-wrap:anywhere]">
            {client.company}
          </span>
        ) : null}
        {client.phone ? <PhoneLink phone={client.phone} /> : null}
        {client.email ? <EmailLink email={client.email} /> : null}
      </span>
      {onRemove ? (
        <Button
          type="button"
          variant="ghost"
          className="h-11 shrink-0"
          disabled={removing}
          aria-label={`Remove ${client.display_name} from the clients`}
          onClick={onRemove}
        >
          Remove
        </Button>
      ) : null}
    </li>
  );
}

/**
 * The project's Team and Clients on the Overview tab (S1-009). Everyone who can see the project
 * sees the names (Field users get a client's name and phone only); add and remove need
 * `projects.manage`. The server enforces every rule, including keeping one Owner or Project
 * Manager on the team (its 422 is shown as a toast).
 */
export function ProjectPeopleSection({ projectId }: ProjectPeopleSectionProps) {
  const people = useProjectPeople(projectId);
  const canManage = usePermission("projects.manage");
  const myId = useQuery(meQuery).data?.user.id;
  const removeMember = useRemoveTeamMember(projectId);
  const removeClient = useRemoveClient(projectId);
  const [teamOpen, setTeamOpen] = useState(false);
  const [clientsOpen, setClientsOpen] = useState(false);

  if (people.isPending) {
    return (
      <div className="flex flex-col gap-3" aria-busy="true" aria-label="Loading people">
        <Skeleton className="h-6 w-24" />
        <Skeleton className="h-16 w-full" />
      </div>
    );
  }
  if (people.isError) {
    return (
      <p role="alert" className="text-sm text-destructive">
        We couldn&apos;t load the people on this project.
      </p>
    );
  }

  const { team, clients } = people.data;
  const onlyMe = team.length === 1 && team[0]?.user_id === myId;

  const addTeam = canManage ? (
    <Button
      type="button"
      variant="outline"
      className="h-11"
      onClick={() => {
        setTeamOpen(true);
      }}
    >
      Add teammates
    </Button>
  ) : null;
  const addClients = canManage ? (
    <Button
      type="button"
      variant="outline"
      className="h-11"
      onClick={() => {
        setClientsOpen(true);
      }}
    >
      Add clients
    </Button>
  ) : null;

  function removeTeamMember(member: ProjectTeamMember) {
    removeMember.mutate(member.user_id, {
      onSuccess: () => {
        toast.success(`${member.name} was removed from the team.`);
      },
      onError: (err) => {
        toast.error(peopleErrorMessage(err));
      },
    });
  }

  function unlinkClient(client: ProjectClient) {
    removeClient.mutate(client.contact_id, {
      onSuccess: () => {
        toast.success(`${client.display_name} was removed from the clients.`);
      },
      onError: (err) => {
        toast.error(peopleErrorMessage(err));
      },
    });
  }

  return (
    <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
      <Block
        title="Team"
        headingId={PROJECT_TEAM_HASH}
        action={team.length > 0 && !onlyMe ? addTeam : null}
      >
        {team.length === 0 || onlyMe ? (
          <EmptyState
            title={onlyMe ? "Only you are on this project" : "No one is on this project yet"}
            hint="Add teammates so they can see this job. Field users only see projects they're on."
            action={addTeam}
          />
        ) : null}
        {team.length > 0 ? (
          <ul aria-label="Team" className="flex flex-col">
            {team.map((member) => (
              <TeamRow
                key={member.user_id}
                member={member}
                removing={removeMember.isPending}
                onRemove={
                  canManage
                    ? () => {
                        removeTeamMember(member);
                      }
                    : null
                }
              />
            ))}
          </ul>
        ) : null}
      </Block>
      <Block
        title="Clients"
        headingId="project-clients-heading"
        action={clients.length > 0 ? addClients : null}
      >
        {clients.length === 0 ? (
          <EmptyState
            title="No clients yet"
            hint="Link the homeowner or client contact for this job."
            action={addClients}
          />
        ) : (
          <ul aria-label="Clients" className="flex flex-col">
            {clients.map((client) => (
              <ClientRow
                key={client.contact_id}
                client={client}
                removing={removeClient.isPending}
                onRemove={
                  canManage
                    ? () => {
                        unlinkClient(client);
                      }
                    : null
                }
              />
            ))}
          </ul>
        )}
      </Block>
      {canManage ? (
        <>
          <TeamPickerSheet
            projectId={projectId}
            onTeam={new Set(team.map((m) => m.user_id))}
            open={teamOpen}
            onOpenChange={setTeamOpen}
          />
          <ClientPickerSheet
            projectId={projectId}
            onProject={new Set(clients.map((c) => c.contact_id))}
            open={clientsOpen}
            onOpenChange={setClientsOpen}
          />
        </>
      ) : null}
    </div>
  );
}
