import { ExternalLinkIcon } from "lucide-react";
import { addressOneLine, mapsUrl } from "@/lib/maps";
import { cn } from "@/lib/utils";
import type { ProjectAddress as Address } from "./options";

/**
 * The address on one line plus an "Open in maps" link (AC5) that opens the phone's map app or a
 * new tab. Shows "No address" when every part is blank.
 */
export function ProjectAddress({ address, className }: { address: Address; className?: string }) {
  const line = addressOneLine(address);
  const url = mapsUrl(address);
  if (!line || !url) {
    return <span className={cn("text-muted-foreground", className)}>No address</span>;
  }
  return (
    <span className={cn("flex min-w-0 flex-col items-start gap-0.5", className)}>
      <span className="max-w-full min-w-0 [overflow-wrap:anywhere]">{line}</span>
      <a
        href={url}
        target="_blank"
        rel="noopener noreferrer"
        className="inline-flex min-h-11 items-center gap-1 text-sm font-medium text-primary underline-offset-4 hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
      >
        Open in maps
        <ExternalLinkIcon aria-hidden="true" className="size-4" />
        <span className="sr-only">(opens in a new tab)</span>
      </a>
    </span>
  );
}
