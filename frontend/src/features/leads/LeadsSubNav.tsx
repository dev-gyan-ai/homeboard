import { Link } from "@tanstack/react-router";
import { cn } from "@/lib/utils";

const tabClass =
  "flex min-h-11 shrink-0 items-center border-b-2 border-transparent px-3 text-sm font-medium whitespace-nowrap text-muted-foreground hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none";
const activeClass = cn(tabClass, "border-primary text-foreground");

/**
 * The Leads area tabs: List, Board, Follow-ups, Website form. A row of links (not ARIA tabs);
 * at 375 px the row scrolls sideways on its own, so the page never does. The List link carries
 * `?view=list`, which tells the list page the user chose it (no redirect to a remembered board).
 */
export function LeadsSubNav() {
  return (
    <nav aria-label="Leads sections" className="min-w-0 border-b">
      <ul className="-mb-px flex overflow-x-auto">
        <li>
          <Link
            to="/leads"
            search={{ view: "list" }}
            className={tabClass}
            activeProps={{ className: activeClass }}
            activeOptions={{ exact: true, includeSearch: false }}
          >
            List
          </Link>
        </li>
        <li>
          <Link to="/leads/board" className={tabClass} activeProps={{ className: activeClass }}>
            Board
          </Link>
        </li>
        <li>
          <Link
            to="/leads/follow-ups"
            className={tabClass}
            activeProps={{ className: activeClass }}
          >
            Follow-ups
          </Link>
        </li>
        <li>
          <Link
            to="/leads/website-form"
            className={tabClass}
            activeProps={{ className: activeClass }}
          >
            Website form
          </Link>
        </li>
      </ul>
    </nav>
  );
}
