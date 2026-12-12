import type { ReactNode } from "react";

export type ProjectPeopleSectionProps = { projectId: string };

/**
 * The project's team and clients on the Overview tab. S1-008 slot (renders nothing); S1-009
 * fills it with the assignment screens for `projectId`.
 */
export const ProjectPeopleSection: (props: ProjectPeopleSectionProps) => ReactNode = () => null;
