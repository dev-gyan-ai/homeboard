import { ApiError, errorDetails } from "@/api/errors";

export type SoleManagerProject = { id: string; name: string };

/** The `id` of the heading of a project's "Team" block; links from the member screens use it as the URL hash. */
export const PROJECT_TEAM_HASH = "project-team-heading";

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * The projects named by a 409 `sole_project_manager` error (S1-015): the member is the only
 * Owner or Project Manager on their teams. Each server detail has the project id in `field` and
 * its name in `message`. Returns null for any other error.
 */
export function soleManagerProjects(err: unknown): SoleManagerProject[] | null {
  if (!(err instanceof ApiError) || err.status !== 409 || err.code !== "sole_project_manager") {
    return null;
  }
  return errorDetails(err).flatMap((detail) =>
    detail.field !== undefined && UUID_PATTERN.test(detail.field)
      ? [{ id: detail.field, name: detail.message }]
      : [],
  );
}

/** The one-line message shown above the project list. */
export function soleManagerMessage(count: number): string {
  return count === 1
    ? "This person is the only Owner or Project Manager on this project. Add another manager to its team first:"
    : "This person is the only Owner or Project Manager on these projects. Add another manager to each team first:";
}
