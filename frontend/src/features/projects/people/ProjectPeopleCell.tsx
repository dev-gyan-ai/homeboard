import type { Project } from "../options";
import { teamNamesText } from "./teamNames";

/**
 * Who the project is for and who works on it, for list rows and cards (S1-009 AC9): the client
 * names (archived contacts included), then up to three team names and "+N".
 */
export function ProjectPeopleCell({ project }: { project: Project }) {
  const clients = project.people.client_names;
  const team = project.people.team.map((person) => person.name);
  return (
    <span className="flex min-w-0 flex-col [overflow-wrap:anywhere]">
      {clients.length > 0 ? (
        <span>
          <span className="text-muted-foreground">
            {clients.length === 1 ? "Client: " : "Clients: "}
          </span>
          <span className="font-medium">{clients.join(", ")}</span>
        </span>
      ) : null}
      {team.length > 0 ? (
        <span>{teamNamesText(team)}</span>
      ) : (
        <span className="text-muted-foreground">No team yet</span>
      )}
    </span>
  );
}
