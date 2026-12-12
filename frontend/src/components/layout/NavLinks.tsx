import { Link } from "@tanstack/react-router";
import { NAV_ITEMS, SETTINGS_NAV_ITEMS, type NavItem } from "@/app/nav";
import { usePermissions } from "@/features/orgs/hooks";
import { hasAnyPermission } from "@/features/orgs/perms";
import { cn } from "@/lib/utils";

const linkClass =
  "flex min-h-11 items-center gap-3 rounded-md px-3 text-sm font-medium hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none";

function NavItemLink({
  item,
  onNavigate,
}: {
  item: NavItem;
  onNavigate?: (() => void) | undefined;
}) {
  const Icon = item.icon;
  return (
    <li>
      <Link
        to={item.to}
        className={linkClass}
        activeProps={{ className: cn(linkClass, "bg-accent") }}
        activeOptions={{ exact: item.exact ?? false }}
        onClick={onNavigate}
      >
        <Icon aria-hidden="true" className="size-4 shrink-0" />
        {item.label}
      </Link>
    </li>
  );
}

/**
 * The builder app's navigation (desktop sidebar and mobile sheet). Entries the role can't open
 * are hidden (S1-001 AC1); the server still enforces every permission.
 */
export function NavLinks({ onNavigate, label }: { onNavigate?: () => void; label: string }) {
  const permissions = usePermissions();
  const visible = (items: readonly NavItem[]) =>
    items.filter((item) => hasAnyPermission(permissions, item.anyOf));
  return (
    <nav aria-label={label} className="flex flex-col gap-4">
      <ul className="flex flex-col gap-1">
        {visible(NAV_ITEMS).map((item) => (
          <NavItemLink key={item.to} item={item} onNavigate={onNavigate} />
        ))}
      </ul>
      <div className="flex flex-col gap-1">
        <p className="px-3 text-xs font-medium tracking-wide text-muted-foreground uppercase">
          Settings
        </p>
        <ul className="flex flex-col gap-1">
          {visible(SETTINGS_NAV_ITEMS).map((item) => (
            <NavItemLink key={item.to} item={item} onNavigate={onNavigate} />
          ))}
        </ul>
      </div>
      {import.meta.env.DEV && (
        <ul className="flex flex-col gap-1">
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
        </ul>
      )}
    </nav>
  );
}
