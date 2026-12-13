import { Link, Outlet } from "@tanstack/react-router";
import { usePermissions } from "@/features/orgs/hooks";
import { hasAnyPermission } from "@/features/orgs/perms";
import { cn } from "@/lib/utils";
import { ProjectFrameHeader } from "./ProjectFrameHeader";
import { PROJECT_TABS } from "./projectTabs";

const tabClass =
  "flex min-h-11 shrink-0 items-center border-b-2 border-transparent px-3 text-sm font-medium whitespace-nowrap text-muted-foreground hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none";

/**
 * The project-detail frame (S1-001 AC3): header, tab bar and the active tab's route. Frozen
 * after S1-001: tickets replace a tab's feature component or append to `projectTabs.ts`.
 * The tab row scrolls sideways on its own, so the page never does at 375 px.
 */
export function ProjectFrame({ projectId }: { projectId: string }) {
  const permissions = usePermissions();
  const tabs = PROJECT_TABS.filter((tab) => !tab.anyOf || hasAnyPermission(permissions, tab.anyOf));
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <ProjectFrameHeader projectId={projectId} />
      <nav aria-label="Project sections" className="min-w-0 border-b">
        <ul className="-mb-px flex overflow-x-auto">
          {tabs.map((tab) => (
            <li key={tab.to}>
              <Link
                to={tab.to}
                params={{ projectId }}
                className={tabClass}
                activeProps={{ className: cn(tabClass, "border-primary text-foreground") }}
                activeOptions={{ exact: tab.exact ?? false }}
              >
                {tab.label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      <div className="min-w-0">
        <Outlet />
      </div>
    </div>
  );
}
