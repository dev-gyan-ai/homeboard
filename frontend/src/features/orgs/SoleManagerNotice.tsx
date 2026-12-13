import { Link } from "@tanstack/react-router";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { soleManagerMessage, soleManagerProjects } from "./soleManager";

/** Where a project's team section lives (the project page's "Team" block). */
export const PROJECT_TEAM_HASH = "project-team-heading";

/**
 * Shown by the member screens when a role change or removal gets a 409 `sole_project_manager`
 * (S1-015 AC6): lists the projects, each linking to its team section so an admin can assign a new
 * manager first. Renders nothing for any other error.
 */
export function SoleManagerNotice({ error }: { error: unknown }) {
  const projects = soleManagerProjects(error);
  if (projects === null) return null;
  return (
    <Alert variant="destructive" role="alert">
      <AlertDescription className="flex flex-col gap-2">
        <span>{soleManagerMessage(projects.length)}</span>
        <ul className="list-disc pl-5">
          {projects.map((project) => (
            <li key={project.id}>
              <Link
                to="/projects/$projectId"
                params={{ projectId: project.id }}
                hash={PROJECT_TEAM_HASH}
                className="font-medium underline"
              >
                {project.name}
              </Link>
            </li>
          ))}
        </ul>
      </AlertDescription>
    </Alert>
  );
}
