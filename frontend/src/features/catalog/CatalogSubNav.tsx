import { Link } from "@tanstack/react-router";
import { cn } from "@/lib/utils";

const tabClass =
  "flex min-h-11 shrink-0 items-center border-b-2 border-transparent px-3 text-sm font-medium whitespace-nowrap text-muted-foreground hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none";
const activeClass = cn(tabClass, "border-primary text-foreground");

/** The Catalog area links: Cost codes, Items, Starter sets. The row scrolls on its own at 375 px. */
export function CatalogSubNav() {
  return (
    <nav aria-label="Catalog sections" className="min-w-0 border-b">
      <ul className="-mb-px flex overflow-x-auto">
        <li>
          <Link
            to="/catalog/cost-codes"
            className={tabClass}
            activeProps={{ className: activeClass }}
          >
            Cost codes
          </Link>
        </li>
        <li>
          <Link to="/catalog/items" className={tabClass} activeProps={{ className: activeClass }}>
            Items
          </Link>
        </li>
        <li>
          <Link
            to="/catalog/starter-sets"
            className={tabClass}
            activeProps={{ className: activeClass }}
          >
            Starter sets
          </Link>
        </li>
      </ul>
    </nav>
  );
}
