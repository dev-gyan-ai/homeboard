import type { LucideIcon } from "lucide-react";
import { ConstructionIcon } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";

/**
 * A screen that a later Sprint 1 ticket replaces (S1-001 AC2): its heading plus a friendly
 * "Coming soon in this sprint" empty state. `level` 2 is for tabs inside a page that already
 * has an h1 (the project frame).
 */
export function PlaceholderPage({
  title,
  icon = ConstructionIcon,
  level = 1,
}: {
  title: string;
  icon?: LucideIcon;
  level?: 1 | 2;
}) {
  const Heading = level === 1 ? "h1" : "h2";
  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <Heading className={level === 1 ? "text-2xl font-semibold" : "text-xl font-semibold"}>
        {title}
      </Heading>
      <EmptyState icon={icon} title="Coming soon in this sprint">
        We&apos;re building this now. Check back soon.
      </EmptyState>
    </div>
  );
}
