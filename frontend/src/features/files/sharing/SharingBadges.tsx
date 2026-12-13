import { Badge } from "@/components/ui/badge";

/**
 * Small badges for each sharing flag that is on (S1-012 AC5): "Client" and "Subs". The label
 * for assistive technology says what they mean ("Shared with client").
 */
export function SharingBadges({
  visibleToClient,
  visibleToSubs,
}: {
  visibleToClient: boolean;
  visibleToSubs: boolean;
}) {
  if (!visibleToClient && !visibleToSubs) return null;
  return (
    <span className="flex flex-wrap gap-1">
      {visibleToClient ? (
        <Badge variant="secondary" aria-label="Shared with client">
          Client
        </Badge>
      ) : null}
      {visibleToSubs ? (
        <Badge variant="secondary" aria-label="Shared with subs">
          Subs
        </Badge>
      ) : null}
    </span>
  );
}
