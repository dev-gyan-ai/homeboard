import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { ProjectTimeline } from "./api";
import { timelineText } from "./timelineText";

/** The next date that matters, as a badge; the word is always shown (colour is not the signal). */
export function TimelineBadge({ timeline }: { timeline: ProjectTimeline }) {
  const text = timelineText(timeline);
  if (text === null) return null;
  return (
    <Badge
      variant="outline"
      className={cn(
        timeline.state === "overdue" && "border-red-300 bg-red-50 text-red-900",
        timeline.state === "no_dates" && "text-muted-foreground",
      )}
    >
      {text}
    </Badge>
  );
}
