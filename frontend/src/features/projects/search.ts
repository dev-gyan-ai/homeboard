import { z } from "zod";
import { PROJECT_STATUSES, type ProjectStatus } from "./options";

/** The projects list's URL state (filters live in the URL; `new` opens the create dialog). */
export type ProjectsSearch = {
  status?: ProjectStatus[];
  q?: string;
  new?: boolean;
};

const statusSchema = z.array(z.enum(PROJECT_STATUSES)).min(1);
const qSchema = z.string().trim().min(1).max(100);

/**
 * `validateSearch` for `/projects`: anything malformed is dropped rather than failing the page,
 * so an old or hand-edited link still opens the list.
 */
export function parseProjectsSearch(search: Record<string, unknown>): ProjectsSearch {
  const out: ProjectsSearch = {};
  const status = statusSchema.safeParse(search["status"]);
  if (status.success) {
    out.status = PROJECT_STATUSES.filter((s) => status.data.includes(s));
  }
  const q = qSchema.safeParse(search["q"]);
  if (q.success) out.q = q.data;
  if (search["new"] === true || search["new"] === "true") out.new = true;
  return out;
}
