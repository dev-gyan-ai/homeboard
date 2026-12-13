import { Link } from "@tanstack/react-router";
import { cn } from "@/lib/utils";

const tabClass =
  "flex min-h-11 shrink-0 items-center border-b-2 border-transparent px-3 text-sm font-medium whitespace-nowrap text-muted-foreground hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none";
const activeClass = cn(tabClass, "border-primary text-foreground");

/** The Estimates area links: Estimates, Templates. The row scrolls on its own at 375 px. */
export function EstimatesSubNav() {
  return (
    <nav aria-label="Estimates sections" className="min-w-0 border-b">
      <ul className="-mb-px flex overflow-x-auto">
        <li>
          <Link
            to="/estimates"
            className={tabClass}
            activeProps={{ className: activeClass }}
            activeOptions={{ exact: true }}
          >
            Estimates
          </Link>
        </li>
        <li>
          <Link
            to="/estimates/templates"
            className={tabClass}
            activeProps={{ className: activeClass }}
          >
            Templates
          </Link>
        </li>
      </ul>
    </nav>
  );
}
