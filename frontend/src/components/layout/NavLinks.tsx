import { Link } from "@tanstack/react-router";
import { cn } from "@/lib/utils";

const linkClass =
  "flex min-h-11 items-center rounded-md px-3 text-sm font-medium hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none";

export function NavLinks({ onNavigate, label }: { onNavigate?: () => void; label: string }) {
  return (
    <nav aria-label={label}>
      <ul className="flex flex-col gap-1">
        <li>
          <Link
            to="/"
            className={linkClass}
            activeProps={{ className: cn(linkClass, "bg-accent") }}
            activeOptions={{ exact: true }}
            onClick={onNavigate}
          >
            Home
          </Link>
        </li>
        <li>
          <Link
            to="/settings/account"
            className={linkClass}
            activeProps={{ className: cn(linkClass, "bg-accent") }}
            onClick={onNavigate}
          >
            Account settings
          </Link>
        </li>
        {import.meta.env.DEV && (
          <>
            <li>
              <Link to="/portal" className={linkClass} onClick={onNavigate}>
                Client portal (preview)
              </Link>
            </li>
            <li>
              <Link to="/sub" className={linkClass} onClick={onNavigate}>
                Sub portal (preview)
              </Link>
            </li>
          </>
        )}
      </ul>
    </nav>
  );
}
