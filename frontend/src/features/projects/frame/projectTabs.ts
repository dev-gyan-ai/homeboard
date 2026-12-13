import type { LinkProps } from "@tanstack/react-router";
import { ESTIMATES_AREA } from "@/features/estimates/perms";
import type { Perm } from "@/features/orgs/perms";

export type ProjectTab = {
  label: string;
  to: NonNullable<LinkProps["to"]>;
  /** Active only on this exact path (Overview is the frame's index). */
  exact?: boolean;
  /** Shown only when the role holds at least one of these; absent means every project viewer. */
  anyOf?: readonly Perm[];
};

/**
 * The project-detail tabs, in order (S1-001 AC3). Later sprints append their tab here; each tab
 * is its own route and feature component.
 */
export const PROJECT_TABS: readonly ProjectTab[] = [
  { label: "Overview", to: "/projects/$projectId", exact: true },
  { label: "Files", to: "/projects/$projectId/files" },
  { label: "Estimate", to: "/projects/$projectId/estimate", anyOf: ESTIMATES_AREA },
];
