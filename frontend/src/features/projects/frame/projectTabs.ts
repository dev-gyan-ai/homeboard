import type { LinkProps } from "@tanstack/react-router";

export type ProjectTab = {
  label: string;
  to: NonNullable<LinkProps["to"]>;
  /** Active only on this exact path (Overview is the frame's index). */
  exact?: boolean;
};

/**
 * The project-detail tabs, in order (S1-001 AC3). Later sprints append their tab here; each tab
 * is its own route and feature component.
 */
export const PROJECT_TABS: readonly ProjectTab[] = [
  { label: "Overview", to: "/projects/$projectId", exact: true },
  { label: "Files", to: "/projects/$projectId/files" },
];
