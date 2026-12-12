import type { Project } from "../options";

/**
 * Who works on the project, for list rows and cards. S1-008 stub (team names from the API's
 * people summary); S1-009 owns it next and adds clients.
 */
export function ProjectPeopleCell({ project }: { project: Project }) {
  const names = project.people.team.map((person) => person.name);
  if (names.length === 0) return <span className="text-muted-foreground">No team yet</span>;
  return <span className="min-w-0 [overflow-wrap:anywhere]">{names.join(", ")}</span>;
}
