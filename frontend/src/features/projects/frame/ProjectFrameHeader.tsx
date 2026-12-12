/** The project's title area. S1-001 placeholder; S1-008 fills it with the project's details. */
export function ProjectFrameHeader({ projectId }: { projectId: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-1" data-project-id={projectId}>
      <h1 className="text-2xl font-semibold">Project</h1>
    </div>
  );
}
